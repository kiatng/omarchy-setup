#!/usr/bin/env python3
"""Read the clock and share location detection with Afterglow."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "omarchy/ambient"))
import location

HOME_ZONE = "UTC"
CACHE = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))) / "omarchy/clock-timezone.json"


def valid_zone(value):
    if not isinstance(value, str) or len(value) > 100 or not re.fullmatch(r"[A-Za-z0-9_+.-]+(?:/[A-Za-z0-9_+.-]+)+", value):
        raise ValueError("Invalid timezone")
    ZoneInfo(value)
    return value


def city_label(value):
    if not isinstance(value, str):
        return "Local"
    value = value.strip()
    if not value or len(value) > 64 or any(not c.isprintable() or c in "<>" for c in value):
        return "Local"
    return value


def read_location():
    current = location.read_current()
    if current and current["timezone"]:
        return valid_zone(current["timezone"]), city_label(current["name"])
    try:
        data = json.loads(CACHE.read_text())
        return valid_zone(data["timezone"]), city_label(data.get("city"))
    except (OSError, ValueError, KeyError):
        return None, "Local"


def detect_zone():
    current = location.resolve_and_save(location.wifi_positioning_enabled())
    if current is None:
        raise ValueError("Location unavailable")
    return valid_zone(current["timezone"]), city_label(current["name"])


def clock_state(zone, now=None, city="Local"):
    now = now or datetime.now(timezone.utc)
    home = now.astimezone(ZoneInfo(HOME_ZONE))
    local = now.astimezone(ZoneInfo(zone)) if zone else None
    return {
        "localZone": zone or "",
        "localCity": city_label(city),
        "homeDate": home.date().isoformat(),
        "homeTime": home.strftime("%H:%M"),
        "localDate": local.date().isoformat() if local else "",
        "localTime": local.strftime("%H:%M") if local else "",
        "showLocal": bool(zone and ZoneInfo(zone) != ZoneInfo(HOME_ZONE)),
    }


def main():
    zone, city = read_location()
    if "--detect" in sys.argv:
        try:
            zone, city = detect_zone()
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            print("Timezone detection failed; retaining last location: " + str(type(error).__name__), file=sys.stderr)
    print(json.dumps(clock_state(zone, city=city)))


if __name__ == "__main__":
    main()
