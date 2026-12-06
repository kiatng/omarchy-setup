#!/usr/bin/python3
"""Antigravity quota through the safe door only (2026-12-06).

Antigravity's terms forbid calling Google's backend (cloudcode-pa.googleapis.com)
directly with the agy sign-in. This reads quota through quota-axi, which asks
Antigravity's own CLI (`agy -p /quota`) and agy's own local language server on
127.0.0.1 - never Google directly. Everything here returns data shaped like the
old quota summary so the panel code is unchanged.
"""
import json
import os
import shutil
import subprocess


def _quota_axi():
  exe = shutil.which("quota-axi") or os.path.expanduser("~/.local/bin/quota-axi")
  out = subprocess.run([exe, "--provider", "agy", "--json", "--no-credential-refresh"],
                       capture_output=True, text=True, timeout=40).stdout
  for p in json.loads(out).get("providers", []):
    if p.get("provider") == "agy":
      return p.get("windows") or []
  return []


def quota_summary():
  """Return {"groups": [...]} like Google's quota summary, or None."""
  try:
    windows = _quota_axi()
  except Exception:
    return None
  gemini, other = [], []
  for w in windows:
    wid = str(w.get("id") or "")
    rem = w.get("percentRemaining")
    if rem is None:
      continue
    bucket = {"bucketId": wid, "displayName": w.get("label") or wid,
              "remainingFraction": max(0.0, min(1.0, float(rem) / 100.0)),
              "resetTime": w.get("resetsAt") or ""}
    bucket["window"] = "5h" if "5h" in wid else ("weekly" if "week" in wid else "")
    (gemini if wid.startswith("gemini") else other).append(bucket)
  groups = []
  if gemini:
    groups.append({"displayName": "Gemini", "buckets": gemini})
  if other:
    groups.append({"displayName": "Claude & GPT", "buckets": other})
  return {"groups": groups, "buckets": gemini} if groups else None


def refuse(*_args, **_kwargs):
  raise RuntimeError("direct calls to Google's Antigravity backend are disabled (Antigravity terms)")
