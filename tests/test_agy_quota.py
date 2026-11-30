import importlib.machinery
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "config/omarchy/plugins/kiat.agents/agy_quota.py"
loader = importlib.machinery.SourceFileLoader("agy_quota", str(MODULE_PATH))
spec = importlib.util.spec_from_loader("agy_quota", loader)
agy_quota = importlib.util.module_from_spec(spec)
loader.exec_module(agy_quota)


class AgyQuotaTests(unittest.TestCase):
  def test_dual_group_fetch_quota_status_parsing(self):
    now_ts = 1796032000.0  # 2026-11-30T09:46:40Z
    summary = {
      "groups": [
        {
          "displayName": "Claude and GPT models",
          "description": "Models within this group: Claude Opus, Claude Sonnet, GPT-OSS",
          "buckets": [
            {
              "bucketId": "3p-5h",
              "displayName": "Five Hour Limit Remaining",
              "description": "You have used some of your 5-hour limit.",
              "refreshWindowLabel": "5h",
              "remainingFraction": 0.4472632,
              "resetTime": "2026-11-30T14:17:33Z",
            },
            {
              "bucketId": "3p-weekly",
              "displayName": "Weekly Limit Remaining",
              "description": "You have used some of your weekly limit.",
              "refreshWindowLabel": "weekly",
              "remainingFraction": 0.7236316,
              "resetTime": "2026-12-07T09:17:33Z",
            },
          ],
        },
        {
          "displayName": "Gemini Models",
          "description": "Models within this group: Gemini Flash, Gemini Pro",
          "buckets": [
            {
              "bucketId": "gemini-5h",
              "displayName": "Five Hour Limit Remaining",
              "refreshWindowLabel": "5h",
              "remainingFraction": 1,
              "resetTime": "2026-11-30T14:46:45Z",
            },
            {
              "bucketId": "gemini-weekly",
              "displayName": "Weekly Limit Remaining",
              "refreshWindowLabel": "weekly",
              "remainingFraction": 1,
              "resetTime": "2026-12-07T09:46:45Z",
            },
          ],
        },
      ]
    }

    groups = agy_quota.parse_quota_summary(summary, now_ts=now_ts)
    self.assertEqual([g["id"] for g in groups], ["gemini", "claude-gpt"])
    self.assertEqual([g["name"] for g in groups], ["Gemini", "Claude & GPT"])

    gemini_windows = groups[0]["windows"]
    self.assertEqual([w["displayTitle"] for w in gemini_windows], ["Weekly", "5-hour"])
    self.assertEqual([w["segments"] for w in gemini_windows], [7, 5])
    self.assertTrue(all(w["percent"] == 0.0 and w["resetsAt"] == "" and w["untouched"] for w in gemini_windows))

    claude_windows = groups[1]["windows"]
    self.assertEqual([w["displayTitle"] for w in claude_windows], ["Weekly", "5-hour"])
    self.assertEqual([w["segments"] for w in claude_windows], [7, 5])
    self.assertAlmostEqual(claude_windows[0]["percent"], 0.2764)
    self.assertEqual(claude_windows[0]["resetsAt"], "2026-12-07T09:17:33+00:00")
    self.assertFalse(claude_windows[0]["untouched"])
    self.assertAlmostEqual(claude_windows[1]["percent"], 0.5527)
    self.assertEqual(claude_windows[1]["resetsAt"], "2026-11-30T14:17:33+00:00")
    self.assertFalse(claude_windows[1]["untouched"])

  def test_fallback_retrieve_user_quota_summary_preserves_claude_label(self):
    now_ts = 1796032000.0
    summary = {
      "groups": [
        {
          "displayName": "Claude and GPT models",
          "description": "Models within this group: Claude Opus 5.5, Claude Sonnet 5.5, GPT-OSS 120B",
          "buckets": [
            {
              "bucketId": "3p-weekly",
              "displayName": "Weekly Limit Remaining",
              "window": "weekly",
              "resetTime": "2026-12-07T09:17:33Z",
              "description": "You have used some of your weekly limit.",
              "remainingFraction": 0.8,
            },
            {
              "bucketId": "3p-5h",
              "displayName": "Five Hour Limit Remaining",
              "window": "5h",
              "resetTime": "2026-11-30T14:17:33Z",
              "description": "You have used some of your 5-hour limit.",
              "remainingFraction": 0.6,
            },
          ],
        }
      ]
    }
    groups = agy_quota.parse_quota_summary(summary, now_ts=now_ts)
    self.assertEqual(len(groups), 1)
    self.assertEqual(groups[0]["id"], "claude-gpt")
    self.assertEqual(groups[0]["name"], "Claude & GPT")
    self.assertEqual([w["displayTitle"] for w in groups[0]["windows"]], ["Weekly", "5-hour"])

  def test_disabled_exhausted_and_expired_cache_handling(self):
    now_ts = 1796032000.0
    summary = {
      "groups": [
        {
          "displayName": "Gemini Models",
          "buckets": [
            {
              "bucketId": "gemini-disabled",
              "displayName": "Weekly Limit Remaining",
              "refreshWindowLabel": "weekly",
              "disabled": True,
              "remainingFraction": 0.5,
              "resetTime": "2026-12-07T09:46:45Z",
            },
            {
              "bucketId": "gemini-5h",
              "displayName": "Five Hour Limit Remaining",
              "refreshWindowLabel": "5h",
              # Proto3 omits zero remainingFraction; resetTime present => 100% used.
              "resetTime": "2026-11-30T14:17:33Z",
            },
          ],
        }
      ]
    }
    groups = agy_quota.parse_quota_summary(summary, now_ts=now_ts)
    self.assertEqual(len(groups), 1)
    self.assertEqual(len(groups[0]["windows"]), 1)
    win = groups[0]["windows"][0]
    self.assertEqual(win["percent"], 1.0)
    self.assertEqual(win["segments"], 5)
    self.assertFalse(win["untouched"])

    cached = {
      "available": True,
      "stale": False,
      "fetchedAtMs": 1796031900000,
      "groups": [
        {
          "id": "claude-gpt",
          "name": "Claude & GPT",
          "description": "Claude",
          "windows": [
            {
              "label": "Session (5-hour)",
              "title": "Session",
              "displayTitle": "5-hour",
              "percent": 0.4,
              "resetsAt": "2026-11-30T09:00:00+00:00",  # Already past now_ts (09:46:40Z)
              "segments": 5,
              "spanMs": 18000000,
              "untouched": False,
            }
          ],
        }
      ],
    }
    expired = agy_quota.expire_cached_record(cached, now_ts=now_ts)
    self.assertIsNotNone(expired)
    ew = expired["groups"][0]["windows"][0]
    self.assertEqual(ew["percent"], 0.0)
    self.assertEqual(ew["resetsAt"], "")
    self.assertTrue(ew["untouched"])

  def test_tiny_usage_with_no_description_keeps_active_reset(self):
    now_ts = 1796032000.0  # 2026-11-30T09:46:40Z
    summary = {
      "groups": [
        {
          "displayName": "Gemini Models",
          "buckets": [
            {
              "bucketId": "gemini-weekly",
              "displayName": "Weekly Limit Remaining",
              "refreshWindowLabel": "weekly",
              # Rounds to 0.0000 used, but is strictly < 1.0 and has a real resetTime.
              "remainingFraction": 0.99996,
              "resetTime": "2026-12-07T09:17:33Z",
            },
            {
              "bucketId": "gemini-5h",
              "displayName": "Five Hour Limit Remaining",
              "refreshWindowLabel": "5h",
              "remainingFraction": 1,
              "resetTime": "2026-11-30T14:46:45Z",
            },
          ],
        }
      ]
    }
    groups = agy_quota.parse_quota_summary(summary, now_ts=now_ts)
    self.assertEqual(len(groups), 1)
    weekly, five_h = groups[0]["windows"]
    self.assertEqual(weekly["percent"], 0.0)
    self.assertEqual(weekly["resetsAt"], "2026-12-07T09:17:33+00:00")
    self.assertFalse(weekly["untouched"])
    self.assertEqual(five_h["percent"], 0.0)
    self.assertEqual(five_h["resetsAt"], "")
    self.assertTrue(five_h["untouched"])

  def test_retrieve_user_quota_summary_active_gemini_and_exhausted_3p(self):
    now_ts = 1796034000.0  # 2026-11-30T10:20:00Z
    summary = {
      "groups": [
        {
          "displayName": "Gemini Models",
          "description": "Models within this group: Gemini 4 Neon, Gemini 4 Carbon, Gemini 4 Argon, Gemini 4 Hydrogen, Gemini 3.8 Flash",
          "buckets": [
            {
              "bucketId": "gemini-weekly",
              "displayName": "Weekly Limit Remaining",
              "window": "weekly",
              "remainingFraction": 0.9916956,
              "resetTime": "2026-12-07T09:36:12Z",
            },
            {
              "bucketId": "gemini-5h",
              "displayName": "Five Hour Limit Remaining",
              "window": "5h",
              "remainingFraction": 0.9667824,
              "resetTime": "2026-11-30T14:36:12Z",
            },
          ],
        },
        {
          "displayName": "Claude and GPT models",
          "description": "Models within this group: Claude Opus 5.5, Claude Sonnet 5.5, GPT-OSS 120B",
          "buckets": [
            {
              "bucketId": "3p-weekly",
              "displayName": "Weekly Limit Remaining",
              "window": "weekly",
              "remainingFraction": 0.5,
              "resetTime": "2026-12-07T09:17:33Z",
            },
            {
              "bucketId": "3p-5h",
              "displayName": "Five Hour Limit Remaining",
              "window": "5h",
              "remainingFraction": 0,
              "resetTime": "2026-11-30T14:17:33Z",
            },
          ],
        },
      ]
    }
    groups = agy_quota.parse_quota_summary(summary, now_ts=now_ts)
    self.assertEqual([g["id"] for g in groups], ["gemini", "claude-gpt"])

    gw, g5 = groups[0]["windows"]
    self.assertEqual([gw["segments"], g5["segments"]], [7, 5])
    self.assertAlmostEqual(gw["percent"], 0.0083)
    self.assertEqual(gw["resetsAt"], "2026-12-07T09:36:12+00:00")
    self.assertFalse(gw["untouched"])
    self.assertAlmostEqual(g5["percent"], 0.0332)
    self.assertEqual(g5["resetsAt"], "2026-11-30T14:36:12+00:00")
    self.assertFalse(g5["untouched"])

    cw, c5 = groups[1]["windows"]
    self.assertEqual([cw["segments"], c5["segments"]], [7, 5])
    self.assertEqual(cw["percent"], 0.5)
    self.assertEqual(c5["percent"], 1.0)
    self.assertEqual(c5["resetsAt"], "2026-11-30T14:17:33+00:00")
    self.assertFalse(c5["untouched"])

  def test_agy_user_agent_format(self):
    ua = agy_quota.agy_user_agent()
    self.assertTrue(ua.startswith("antigravity/cli/"), ua)
    self.assertIn("aidev_client; os_type=", ua)

  def test_markup_neutralization_and_bounds(self):
    now_ts = 1796032000.0
    groups_in = []
    for i in range(12):
      buckets = []
      for j in range(12):
        buckets.append({
          "bucketId": f"b-{j}",
          "displayName": f"<img src=\"https://example.invalid/{j}\"> " + ("x" * 60),
          "refreshWindowLabel": "weekly" if j == 0 else "5h",
          "remainingFraction": 0.5,
          "resetTime": "2026-12-07T09:17:33Z",
        })
      groups_in.append({
        "displayName": f"<script>alert({i})</script> Custom " + ("Name" * 20),
        "description": "<b>Desc</b>\n\t" + ("d" * 300),
        "buckets": buckets,
      })

    parsed = agy_quota.parse_quota_summary({"groups": groups_in}, now_ts=now_ts)
    self.assertEqual(len(parsed), agy_quota.MAX_GROUPS)
    for g in parsed:
      self.assertNotIn("<", g["name"])
      self.assertNotIn(">", g["name"])
      self.assertNotIn("<", g["description"])
      self.assertNotIn(">", g["description"])
      self.assertLessEqual(len(g["name"]), agy_quota.MAX_NAME_LEN)
      self.assertLessEqual(len(g["description"]), agy_quota.MAX_DESC_LEN)
      self.assertEqual(len(g["windows"]), agy_quota.MAX_BUCKETS_PER_GROUP)


if __name__ == "__main__":
  unittest.main()
