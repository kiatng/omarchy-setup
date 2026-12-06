#!/usr/bin/python3
"""Safe stand-in for /usr/share/omarchy/bin/omarchy-agent-usage-agy (2026-12-06).

Omarchy's collector asks Google's backend (daily-cloudcode-pa.googleapis.com) for
Antigravity limits with the agy sign-in, which Antigravity's terms forbid. This
runs that collector for its local-only parts (token history, sessions) but swaps
its limit reading for agy_safe (quota-axi -> agy's own CLI / local server) and
blocks every network path to Google.
"""
import os
import runpy
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agy_safe  # noqa: E402

collector = os.path.join(os.environ.get("OMARCHY_PATH", "/usr/share/omarchy"), "bin", "omarchy-agent-usage-agy")
g = runpy.run_path(collector, run_name="omarchy_agy_safe")
real = g["main"].__globals__
real["post"] = agy_safe.refuse
real["omp_answer"] = lambda *a, **k: None


def collect_limits(entries, force):
  result = {"limits": [], "tierLabel": "Ultra", "usageStatusText": "", "authHelpText": "",
            "live": False, "fetchedAtMs": 0, "retryAdvised": False}
  summary = agy_safe.quota_summary()
  limits = real["extract_limits"](summary) if summary else None
  if limits is None:
    result.update(usageStatusText="Antigravity limits unavailable")
    return result
  result.update(limits=limits, live=True, fetchedAtMs=int(time.time() * 1000))
  return result


real["collect_limits"] = collect_limits
sys.exit(real["main"]())
