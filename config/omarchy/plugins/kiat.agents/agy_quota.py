#!/usr/bin/python3
"""Read Antigravity (agy) model-group quotas (Gemini and Claude & GPT)."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import runpy
import shutil
import subprocess
import sys
import time
import urllib.request

sys.dont_write_bytecode = True

DEFAULT_CLOUD_CODE_URL = "https://daily-cloudcode-pa.googleapis.com"
DEFAULT_AGY_VERSION = "1.5.20"
CACHE_TTL_SEC = 60
HTTP_TIMEOUT_SEC = 8
MAX_GROUPS = 8
MAX_BUCKETS_PER_GROUP = 8
MAX_NAME_LEN = 40
MAX_DESC_LEN = 160
WEEK_SPAN_MS = 7 * 24 * 3600 * 1000
FIVE_HOUR_SPAN_MS = 5 * 3600 * 1000
UNTOUCHED_RESET_TOLERANCE_SEC = 300


def sanitize_text(value, max_len=MAX_DESC_LEN):
  """Normalize whitespace, neutralize markup delimiters, and bound length."""
  if value is None or isinstance(value, bool):
    return ""
  text = str(value)
  text = re.sub(r"[\x00-\x1f\x7f]+", " ", text)
  text = re.sub(r"\s+", " ", text).strip()
  text = text.replace("<", "‹").replace(">", "›")
  if max_len > 0 and len(text) > max_len:
    return text[: max_len - 1].rstrip() + "…"
  return text


def parse_time(value):
  """Parse an ISO timestamp or epoch into UTC datetime, or None if invalid."""
  if value is None or value == "" or isinstance(value, bool):
    return None
  try:
    if isinstance(value, (int, float)) or str(value).isdigit():
      stamp = float(value)
      if not math.isfinite(stamp) or stamp <= 0:
        return None
      parsed = datetime.fromtimestamp(stamp / 1000 if stamp > 1e12 else stamp, timezone.utc)
    else:
      parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
      if not parsed.tzinfo:
        parsed = parsed.replace(tzinfo=timezone.utc)
  except (ValueError, OverflowError, OSError):
    return None
  if parsed == datetime.min.replace(tzinfo=timezone.utc):
    return None
  if parsed.year < 2000 or parsed.year > 2100:
    return None
  return parsed


def _raw_remaining_fraction(bucket):
  remaining = bucket.get("remainingFraction", bucket.get("remaining_fraction"))
  if remaining is None or isinstance(remaining, bool):
    return None
  try:
    remaining_f = float(remaining)
  except (TypeError, ValueError):
    return None
  return remaining_f if math.isfinite(remaining_f) else None


def bucket_used(bucket):
  """Return fraction used in [0.0, 1.0], or None if disabled/invalid."""
  if not isinstance(bucket, dict) or bucket.get("disabled") is True:
    return None
  remaining_f = _raw_remaining_fraction(bucket)
  if remaining_f is not None:
    return round(max(0.0, min(1.0, 1.0 - remaining_f)), 4)
  raw_remaining = bucket.get("remainingFraction", bucket.get("remaining_fraction"))
  amount = bucket.get("remainingAmount", bucket.get("remaining_amount"))
  reset_dt = parse_time(bucket.get("resetTime") or bucket.get("reset_time"))
  if raw_remaining is None and amount is not None:
    return 1.0 if amount in (0, "0") and not isinstance(amount, bool) else None
  if raw_remaining is None and reset_dt is not None:
    return 1.0
  return None


def _group_identity(raw_name):
  cleaned = sanitize_text(raw_name, MAX_NAME_LEN)
  lower = cleaned.lower()
  if "gemini" in lower:
    return "gemini", "Gemini", 0
  if "claude" in lower:
    return "claude-gpt", "Claude & GPT", 1
  stripped = re.sub(r"\s+models$", "", cleaned, flags=re.IGNORECASE).strip()
  display = sanitize_text(stripped or cleaned or "Models", MAX_NAME_LEN)
  slug = re.sub(r"[^a-z0-9]+", "-", display.lower()).strip("-") or "group"
  return slug, display, 2


def _bucket_window_meta(bucket):
  window = str(bucket.get("refreshWindowLabel") or bucket.get("window") or "").lower()
  bucket_id = str(bucket.get("bucketId") or bucket.get("bucket_id") or "").lower()
  raw_name = sanitize_text(bucket.get("displayName") or bucket.get("display_name") or "", MAX_NAME_LEN)
  lower_name = raw_name.lower()

  combined = " ".join((window, bucket_id, lower_name))
  if "week" in combined:
    return {
      "label": "Weekly (7-day)",
      "title": "Weekly",
      "displayTitle": "Weekly",
      "segments": 7,
      "spanMs": WEEK_SPAN_MS,
      "order": 0,
    }
  if "5h" in combined or "five" in combined:
    return {
      "label": "Session (5-hour)",
      "title": "Session",
      "displayTitle": "5-hour",
      "segments": 5,
      "spanMs": FIVE_HOUR_SPAN_MS,
      "order": 1,
    }
  clean_title = raw_name or "Limit"
  return {
    "label": clean_title,
    "title": clean_title,
    "displayTitle": clean_title,
    "segments": 7,
    "spanMs": 0,
    "order": 2,
  }


def parse_quota_summary(summary, now_ts=None):
  """Normalize a Cloud Code / AICode quotaSummary object into bounded display groups."""
  if not isinstance(summary, dict) or "error" in summary:
    return []
  raw_groups = summary.get("groups")
  if not isinstance(raw_groups, list):
    return []

  if now_ts is None:
    now_ts = time.time()

  parsed_groups = []
  for seq, group in enumerate(raw_groups[:MAX_GROUPS]):
    if not isinstance(group, dict):
      continue
    raw_buckets = group.get("buckets")
    if not isinstance(raw_buckets, list):
      continue

    group_id, group_name, group_order = _group_identity(group.get("displayName") or group.get("display_name") or "")
    group_desc = sanitize_text(group.get("description") or "", MAX_DESC_LEN)

    windows = []
    for b_seq, bucket in enumerate(raw_buckets[:MAX_BUCKETS_PER_GROUP]):
      percent = bucket_used(bucket)
      if percent is None:
        continue

      meta = _bucket_window_meta(bucket)
      reset_dt = parse_time(bucket.get("resetTime") or bucket.get("reset_time"))
      raw_remaining = _raw_remaining_fraction(bucket)
      is_full_exact = raw_remaining is not None and raw_remaining >= 1.0

      is_untouched = False
      resets_at = ""
      if reset_dt is not None and reset_dt.timestamp() <= now_ts:
        percent = 0.0
        is_untouched = True
      elif is_full_exact:
        if reset_dt is None:
          is_untouched = True
        else:
          reset_ts = reset_dt.timestamp()
          span_sec = meta["spanMs"] / 1000.0 if meta["spanMs"] > 0 else 0.0
          if span_sec > 0 and abs((reset_ts - now_ts) - span_sec) <= UNTOUCHED_RESET_TOLERANCE_SEC:
            is_untouched = True
          else:
            resets_at = reset_dt.isoformat()
      elif reset_dt is not None:
        resets_at = reset_dt.isoformat()

      windows.append((
        (meta["order"], b_seq),
        {
          "label": meta["label"],
          "title": meta["title"],
          "displayTitle": meta["displayTitle"],
          "percent": percent,
          "resetsAt": resets_at,
          "segments": meta["segments"],
          "spanMs": meta["spanMs"],
          "untouched": is_untouched,
        },
      ))

    if not windows:
      continue

    windows.sort(key=lambda item: item[0])
    parsed_groups.append((
      (group_order, seq),
      {
        "id": group_id,
        "name": group_name,
        "description": group_desc,
        "windows": [w for _, w in windows],
      },
    ))

  parsed_groups.sort(key=lambda item: item[0])
  return [g for _, g in parsed_groups]


def expire_cached_record(record, now_ts=None):
  """Clear any expired window resets in a cached record."""
  if not isinstance(record, dict):
    return None
  if now_ts is None:
    now_ts = time.time()
  groups = record.get("groups")
  if not isinstance(groups, list) or not groups:
    return None

  out_groups = []
  for group in groups[:MAX_GROUPS]:
    if not isinstance(group, dict):
      continue
    windows = group.get("windows")
    if not isinstance(windows, list) or not windows:
      continue
    out_windows = []
    for win in windows[:MAX_BUCKETS_PER_GROUP]:
      if not isinstance(win, dict):
        continue
      copy = dict(win)
      reset_dt = parse_time(copy.get("resetsAt"))
      if reset_dt is not None and reset_dt.timestamp() <= now_ts:
        copy["percent"] = 0.0
        copy["resetsAt"] = ""
        copy["untouched"] = True
      out_windows.append(copy)
    if out_windows:
      g_copy = dict(group)
      g_copy["windows"] = out_windows
      out_groups.append(g_copy)

  if not out_groups:
    return None
  result = dict(record)
  result["groups"] = out_groups
  return result


def _cache_path(entry):
  identity = entry.get("email") or entry.get("refresh") or entry.get("accessToken")
  if not identity:
    return None
  digest = hashlib.sha256(str(identity).encode("utf-8")).hexdigest()[:16]
  cache_home = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache"))
  return cache_home / "omarchy" / "agent-usage" / f"agy-quota-{digest}.json"


def _read_cache(entry):
  path = _cache_path(entry)
  if path is None:
    return None
  try:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else None
  except (OSError, ValueError):
    return None


def _write_cache(entry, payload):
  path = _cache_path(entry)
  if path is None:
    return
  path.parent.mkdir(parents=True, exist_ok=True)
  tmp = path.with_suffix(f".tmp.{os.getpid()}")
  fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
  try:
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
      json.dump(payload, fh)
  except Exception:
    try:
      tmp.unlink(missing_ok=True)
    except OSError:
      pass
    raise
  os.replace(tmp, path)


def load_agy_collector():
  os.environ.setdefault("OMARCHY_PATH", "/usr/share/omarchy")
  collector = shutil.which("omarchy-agent-usage-agy") or "/usr/share/omarchy/bin/omarchy-agent-usage-agy"
  return runpy.run_path(collector)


def agy_user_agent():
  version = DEFAULT_AGY_VERSION
  agy_bin = shutil.which("agy")
  if agy_bin:
    try:
      raw = subprocess.check_output([agy_bin, "--version"], text=True, stderr=subprocess.DEVNULL, timeout=2).strip()
      match = re.match(r"^\d+\.\d+\.\d+", raw)
      if match:
        version = match.group(0)
    except Exception:
      pass
  plat = sys.platform
  os_type = "darwin" if plat == "darwin" else ("windows" if plat.startswith("win") else "linux")
  machine = platform.machine().lower()
  if machine in ("x86_64", "amd64"):
    arch = "amd64"
  elif machine in ("aarch64", "arm64"):
    arch = "arm64"
  else:
    arch = machine or "amd64"
  return f"antigravity/cli/{version} (aidev_client; os_type={os_type}; arch={arch})"


def post_cloud_code(endpoint, token, body, open_json, user_agent):
  base = (os.environ.get("CLOUD_CODE_URL") or DEFAULT_CLOUD_CODE_URL).rstrip("/")
  if not base.startswith("https://"):
    base = DEFAULT_CLOUD_CODE_URL
  request = urllib.request.Request(
    f"{base}/v1internal:{endpoint}",
    data=json.dumps(body or {}).encode("utf-8"),
    headers={
      "Authorization": f"Bearer {token}",
      "Content-Type": "application/json",
      "User-Agent": user_agent,
    },
  )
  return open_json(request, timeout=HTTP_TIMEOUT_SEC)


def fetch_cloud_code_quota_summary(token, mod, user_agent):
  open_json = mod["open_json"]
  assist = post_cloud_code("loadCodeAssist", token, {}, open_json, user_agent)
  project = mod["project_body"](assist)
  summary = post_cloud_code("retrieveUserQuotaSummary", token, project, open_json, user_agent)
  if not isinstance(summary, dict) or not isinstance(summary.get("groups"), list):
    return None
  return summary


def collect_agy_quota(force=False):
  mod = load_agy_collector()
  entries = mod["logins"]()
  if not entries:
    return {"available": False}

  now = time.time()
  token_fresh = mod["token_fresh"]
  ordered = sorted(entries, key=lambda e: (not token_fresh(e, now), -float(e.get("expiresAt") or 0)))
  fresh = [e for e in ordered if token_fresh(e, now)]

  if not force:
    for entry in fresh:
      cached = expire_cached_record(_read_cache(entry), now)
      if cached and cached.get("available"):
        fetched_ms = float(cached.get("fetchedAtMs") or 0)
        if fetched_ms > 0 and (now * 1000.0 - fetched_ms) < CACHE_TTL_SEC * 1000.0:
          cached["stale"] = False
          return cached

  http_error = mod["HttpError"]
  user_agent = agy_user_agent()

  for entry in fresh:
    token = entry.get("accessToken") or ""
    if not token:
      continue
    groups = []

    try:
      summary = fetch_cloud_code_quota_summary(token, mod, user_agent)
      if summary is not None:
        groups = parse_quota_summary(summary, now)
    except http_error as err:
      if err.status in (401, 403):
        continue
    except Exception:
      pass

    if groups:
      fetched_ms = int(now * 1000)
      record = {
        "available": True,
        "stale": False,
        "fetchedAtMs": fetched_ms,
        "groups": groups,
      }
      try:
        _write_cache(entry, record)
      except OSError:
        pass
      return record

  for entry in ordered:
    cached = expire_cached_record(_read_cache(entry), now)
    if cached and cached.get("available"):
      cached["stale"] = True
      return cached

  return {"available": False}


def main():
  parser = argparse.ArgumentParser(description="Print normalized Antigravity quota groups as JSON.")
  parser.add_argument("--force", action="store_true")
  args = parser.parse_args()
  try:
    result = collect_agy_quota(force=args.force)
  except Exception:
    result = {"available": False}
  print(json.dumps(result))
  return 0


if __name__ == "__main__":
  raise SystemExit(main())
