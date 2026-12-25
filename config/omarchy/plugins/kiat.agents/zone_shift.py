#!/usr/bin/env python3
"""How far to move timestamps so they read in the detected location's time.

QML formats dates only in the computer's own timezone, which stays at home while
travelling. This prints spans of [start, shift, offset], all in seconds: from
`start` on, add `shift` to a timestamp before formatting it; `offset` is the
location's UTC offset then. No known location prints no spans.
"""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

CACHE = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))) / "omarchy/ambient-location.json"


def spans(zone, now, system=None, days=400):
    """Hourly scan, keeping only the instants where either offset changes."""
    found = []
    moment = now.replace(minute=0, second=0, microsecond=0) - timedelta(days=1)
    end = now + timedelta(days=days)
    while moment < end:
        target = int(moment.astimezone(zone).utcoffset().total_seconds())
        shift = target - int(moment.astimezone(system).utcoffset().total_seconds())
        if not found or found[-1][1:] != [shift, target]:
            found.append([int(moment.timestamp()), shift, target])
        moment += timedelta(hours=1)
    return found


def location_zone():
    try:
        return ZoneInfo(json.loads(CACHE.read_text())["timezone"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def main():
    zone = location_zone()
    print(json.dumps(spans(zone, datetime.now(timezone.utc)) if zone else []))


if __name__ == "__main__":
    main()
