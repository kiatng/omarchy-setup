"""Where is this laptop? Nearby Wi-Fi first, IP location as the fallback.

IP geolocation reports where the network's traffic comes out: often a city
hundreds of kilometres away, and the wrong country on a roaming hotspot or VPN.
With Wi-Fi positioning enabled, resolve() therefore tries:

  1. routers already positioned before, recognised locally (nothing is sent)
  2. BeaconDB, then Apple's unofficial database if that is also enabled
  3. the last Wi-Fi fix, for three days, and after that while a router it was
     held on is still in range: where no database knows the routers, the IP
     city is usually the worse guess. Evidence of another country drops it
  4. the IP city, while the country code in nearby beacons does not contradict it
     (off a metered hotspot, that takes routers from two manufacturers agreeing)

and when the IP city is contradicted or unconfirmed:

  5. a place remembered from a network whose access points are in range
  6. a remembered place in the beacon country, the most recent Wi-Fi fix first
  7. a city from the user's Elsewhen list (shell.json) in that country
  8. the country's principal city from the system timezone table
  9. the IP city, marked unverified

Nothing here names a particular city. All calls block: use a worker thread.
"""
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

GEO_URL = "https://geo.omarchy.org/"
BEACONDB_URL = "https://api.beacondb.net/v1/geolocate"
APPLE_URL = "https://gs-loc.apple.com/clls/wloc"
APPLE_AGENT = "locationd/1753.17 CFNetwork/889.9 Darwin/17.2.0"
PHOTON_URL = "https://photon.komoot.io/reverse"
MAX_BYTES = 131072
MAX_PLACES = 30
MAX_PLACE_APS = 40
FRESH_SCAN_MS = 90_000
HOLD_SECONDS = 3 * 86400
ZONE_TAB = Path("/usr/share/zoneinfo/zone.tab")
COUNTRY_TAB = Path("/usr/share/zoneinfo/iso3166.tab")
SHELL_CONFIG = Path.home() / ".config/omarchy/shell.json"
MAC = re.compile(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}")


def _state_dir():
    return Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "omarchy"


PLACES_PATH = _state_dir() / "ambient-places.json"
CURRENT_PATH = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))) / "omarchy/ambient-location.json"
SETTINGS_PATH = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "omarchy/ambient/settings.json"


# ---------------------------------------------------------------- validation
def text(value, limit=80):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError("Invalid text")
    value = " ".join("".join(c for c in value if not unicodedata.category(c).startswith("C")).split())
    if not value:
        raise ValueError("Empty text")
    return value


def number(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Invalid number")
    if not low <= value <= high or not math.isfinite(value):
        raise ValueError("Number outside bounds")
    return value


def zone(value):
    if not isinstance(value, str) or len(value) > 100 or not re.fullmatch(r"[A-Za-z0-9_+.-]+(?:/[A-Za-z0-9_+.-]+)*", value):
        raise ValueError("Invalid timezone")
    ZoneInfo(value)
    return value


def place(value):
    """Validate a location from any source (network, cache, or config)."""
    if not isinstance(value, dict):
        raise ValueError("Invalid location")
    country = value.get("country")
    if not isinstance(country, str) or not re.fullmatch("[A-Z]{2}", country):
        raise ValueError("Invalid country")
    timezone = value.get("timezone")
    return {
        "name": text(value.get("name")), "country": country,
        "latitude": number(value.get("latitude"), -90, 90),
        "longitude": number(value.get("longitude"), -180, 180),
        "timezone": zone(timezone) if timezone is not None else None,
    }


def fetch(url, data=None, content_type=None, agent="ambient-screensaver"):
    command = ["curl", "-q", "-fsS", "--proto", "=https", "--connect-timeout", "3",
               "--max-time", "8", "--max-filesize", str(MAX_BYTES), "-A", agent]
    if data is not None:
        command += ["-H", "Content-Type: " + content_type, "--data-binary", "@-"]
    result = subprocess.run(command + [url], input=data, capture_output=True, timeout=10, check=True)
    if len(result.stdout) > MAX_BYTES:
        raise ValueError("Oversized response")
    return result.stdout


def json_request(url, body=None):
    data = None if body is None else json.dumps(body).encode()
    value = json.loads(fetch(url, data, "application/json"))
    if not isinstance(value, dict):
        raise ValueError("Expected object")
    return value


def distance_km(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a["latitude"], a["longitude"], b["latitude"], b["longitude"]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 12742 * math.asin(min(1, math.sqrt(h)))


# ------------------------------------------------------------ Wi-Fi evidence
def _run(command, timeout=6):
    return subprocess.run(command, capture_output=True, timeout=timeout, check=True).stdout.decode("utf-8", "replace")


def wireless_interface():
    try:
        for entry in sorted(Path("/sys/class/net").iterdir()):
            if (entry / "wireless").exists() and re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", entry.name):
                return entry.name
    except OSError:
        pass
    return None


def parse_scan(dump):
    """Parse `iw dev <if> scan dump` into access points."""
    aps, current = [], None
    for line in dump.splitlines():
        head = re.match(r"BSS ([0-9a-f:]{17})\(on [^)]*\)(.*)", line)
        if head:
            current = {"bssid": head.group(1), "associated": "associated" in head.group(2),
                       "signal": None, "frequency": None, "country": None, "age_ms": None}
            aps.append(current)
            continue
        if current is None:
            continue
        line = line.strip()
        try:
            if line.startswith("signal:"):
                current["signal"] = max(-120, min(0, round(float(line.split()[1]))))
            elif line.startswith("freq:"):
                current["frequency"] = int(float(line.split()[1]))
            elif line.startswith("last seen:") and line.endswith("ms ago"):
                current["age_ms"] = int(line.split()[2])
            elif line.startswith("Country:"):
                code = line.split()[1]
                if re.fullmatch("[A-Z]{2}", code):
                    current["country"] = code
        except (ValueError, IndexError):
            continue
    return [ap for ap in aps if MAC.fullmatch(ap["bssid"])][:200]


def _mobile(ap):
    # Locally administered addresses are randomised (phone hotspots, guest
    # radios): useless as a landmark and nobody's business upstream.
    return ap["bssid"][1] in "26ae"


def beacon_country(aps):
    """Most-advertised country code among access points heard recently."""
    votes = {}
    for ap in aps:
        if ap["country"] and (ap["associated"] or (ap["age_ms"] is not None and ap["age_ms"] <= FRESH_SCAN_MS)):
            votes[ap["country"]] = votes.get(ap["country"], 0) + (2 if ap["associated"] else 1)
    if not votes:
        return None
    best = max(votes.values())
    winners = sorted(code for code, count in votes.items() if count == best)
    return winners[0] if len(winners) == 1 else None


def country_makers(aps, code):
    """How many router manufacturers, heard recently, advertise this country."""
    # One site often runs several identical routers, all set up wrongly alike.
    return len({ap["bssid"][:8] for ap in aps
                if ap["country"] == code and not _mobile(ap)
                and (ap["associated"] or (ap["age_ms"] is not None and ap["age_ms"] <= FRESH_SCAN_MS))})


def wifi_evidence(rescan=True):
    """Nearby access points, their consensus country, and whether we are tethered."""
    evidence = {"aps": [], "country": None, "metered": False, "interface": wireless_interface()}
    iface = evidence["interface"]
    if not iface:
        return evidence
    try:
        aps = parse_scan(_run(["iw", "dev", iface, "scan", "dump"]))
        others = [ap["age_ms"] for ap in aps if not ap["associated"] and ap["age_ms"] is not None]
        if rescan and (not others or min(others) > FRESH_SCAN_MS):
            subprocess.run(["nmcli", "device", "wifi", "rescan", "ifname", iface], capture_output=True, timeout=6)
            time.sleep(4)
            aps = parse_scan(_run(["iw", "dev", iface, "scan", "dump"]))
        evidence["aps"] = aps
        evidence["country"] = beacon_country(aps)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        metered = _run(["nmcli", "-t", "-f", "GENERAL.METERED", "device", "show", iface])
        evidence["metered"] = metered.split(":", 1)[-1].strip().startswith("yes")
    except (OSError, subprocess.SubprocessError):
        pass
    return evidence


def landmarks(evidence):
    """Fixed access points in range, strongest first."""
    fresh = [ap for ap in evidence["aps"] if not _mobile(ap) and not (ap["associated"] and evidence["metered"])
             and (ap["associated"] or (ap["age_ms"] is not None and ap["age_ms"] <= FRESH_SCAN_MS))]
    return sorted(fresh, key=lambda ap: ap["signal"] if ap["signal"] is not None else -200, reverse=True)


# ------------------------------------------------------------- places store
def load_places(path=None):
    path = Path(path) if path is not None else PLACES_PATH
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
        value = json.loads(raw) if len(raw) <= MAX_BYTES else None
        places = []
        for item in value["places"][:MAX_PLACES]:
            try:
                entry = place(item)
                for key in ("bssids", "held"):
                    entry[key] = [b for b in item.get(key, []) if isinstance(b, str) and MAC.fullmatch(b)][:MAX_PLACE_APS]
                entry["seen_at"] = number(item.get("seen_at"), 0, 4e9)
                entry["wifi"] = item.get("wifi") is True
                places.append(entry)
            except (ValueError, TypeError, AttributeError):
                continue
        return places
    except (OSError, ValueError, KeyError, TypeError):
        return []


def remember_place(geo, evidence=None, path=None, now=None):
    """Record a trusted location.

    Pass `evidence` only for a Wi-Fi fix: an IP city is too coarse to say which
    routers are there.
    """
    path = Path(path) if path is not None else PLACES_PATH
    now = time.time() if now is None else now
    places = load_places(path)
    seen = [ap["bssid"] for ap in landmarks(evidence)] if evidence else []
    for entry in places:
        for key in ("bssids", "held"):
            entry[key] = [b for b in entry[key] if b not in seen]
    match = next((p for p in places if p["country"] == geo["country"] and distance_km(p, geo) <= 15), None)
    if match:
        places.remove(match)
        if match["wifi"] and not evidence:
            geo = match
        seen += [b for b in match["bssids"] if b not in seen]
    wifi = bool(evidence) or bool(match and match["wifi"])
    # A new fix frees the hold to anchor on the next unknown site.
    held = match["held"] if match and not evidence else []
    places.insert(0, dict(geo, bssids=seen[:MAX_PLACE_APS], held=held, seen_at=now, wifi=wifi))
    save_places(places, path)


def save_places(places, path=None):
    path = Path(path) if path is not None else PLACES_PATH
    raw = json.dumps({"version": 1, "places": places[:MAX_PLACES]}, ensure_ascii=True, allow_nan=False)
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, prefix=".ambient-places-", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(raw)
        temporary.replace(path)
    except OSError:
        pass
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def held_place(places, here, country, now):
    """The Wi-Fi fix to keep reporting where no database knows the routers."""
    fixes = [p for p in places if p["wifi"]]
    held = next((p for p in fixes if here & set(p["held"])), None)
    if held is None:
        last = max(fixes, key=lambda p: p["seen_at"], default=None)
        held = last if last and now - last["seen_at"] <= HOLD_SECONDS else None
    return held if held and (country is None or held["country"] == country) else None


def anchor_hold(places, held, here):
    """Tie a held fix to the routers around it, so it can outlast HOLD_SECONDS.

    Only one site is anchored: routers sharing nothing with it mean we have
    moved, and there the hold must still expire.
    """
    if not here or (held["held"] and not here & set(held["held"])):
        return False
    for entry in places:
        entry["held"] = [b for b in entry["held"] if b not in here]
    held["held"] = (sorted(here) + held["held"])[:MAX_PLACE_APS]
    return True


# ------------------------------------------------------- offline references
def country_name(code):
    try:
        for line in COUNTRY_TAB.read_text().splitlines():
            if line.startswith(code + "\t"):
                return text(line.split("\t", 1)[1], 60)
    except (OSError, ValueError):
        pass
    return code


def _zone_rows():
    try:
        for line in ZONE_TAB.read_text().splitlines():
            if line.startswith("#"):
                continue
            parts = line.split("\t")
            match = re.fullmatch(r"([+-])(\d\d)(\d\d)(\d\d)?([+-])(\d\d\d)(\d\d)(\d\d)?", parts[1]) if len(parts) >= 3 else None
            if not match:
                continue
            g = match.groups()
            latitude = (int(g[1]) + int(g[2]) / 60 + int(g[3] or 0) / 3600) * (-1 if g[0] == "-" else 1)
            longitude = (int(g[5]) + int(g[6]) / 60 + int(g[7] or 0) / 3600) * (-1 if g[4] == "-" else 1)
            yield parts[0], parts[2], round(latitude, 4), round(longitude, 4)
    except OSError:
        return


def zone_country(name):
    return next((code for code, zone_name, _, _ in _zone_rows() if zone_name == name), None)


def principal_city(code):
    """The first timezone city the tz database lists for a country."""
    for country, zone_name, latitude, longitude in _zone_rows():
        if country == code:
            try:
                return place({"name": zone_name.rsplit("/", 1)[-1].replace("_", " "), "country": code,
                              "latitude": latitude, "longitude": longitude, "timezone": zone_name})
            except ValueError:
                continue
    return None


def elsewhen_cities(config_path=None):
    """Cities with coordinates from the user's own Elsewhen bar widget."""
    found = []
    try:
        config = json.loads((Path(config_path) if config_path is not None else SHELL_CONFIG).read_text())
        for widgets in config["bar"]["layout"].values():
            for widget in widgets:
                if not isinstance(widget, dict) or not isinstance(widget.get("cities"), list):
                    continue
                for city in widget["cities"][:40]:
                    try:
                        code = zone_country(zone(city["zone"]))
                        found.append(place({"name": city["name"], "country": code, "latitude": city["lat"],
                                            "longitude": city["lon"], "timezone": city["zone"]}))
                    except (ValueError, KeyError, TypeError):
                        continue
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return found


# ------------------------------------------------------------ Apple database
# The request and reply are protobuf messages behind a short binary header.
def _varint(value):
    out = bytearray()
    while value > 0x7f:
        out.append(value & 0x7f | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def _fields(data):
    """(field number, value) pairs; only varints and byte strings occur."""
    index = 0

    def varint():
        nonlocal index
        value = 0
        for shift in range(0, 70, 7):
            byte = data[index]
            index += 1
            value |= (byte & 0x7f) << shift
            if byte < 0x80:
                return value
        raise ValueError("Oversized varint")

    while index < len(data):
        key = varint()
        if key & 7 == 0:
            yield key >> 3, varint()
        elif key & 7 == 2:
            size = varint()
            yield key >> 3, data[index:index + size]
            index += size
        else:
            raise ValueError("Unsupported wire type")


def apple_lookup(bssids):
    """{bssid: {latitude, longitude}} for the routers Apple knows."""
    message = b""
    for bssid in bssids:
        router = b"\x0a" + _varint(len(bssid)) + bssid.encode()
        message += b"\x12" + _varint(len(router)) + router
    message += b"\x18\x00\x20\x01"  # answer for these routers only, not their neighbours
    body = (b"\x00\x01\x00\x05en_US\x00\x13com.apple.locationd\x00\x0a8.1.12B411\x00\x00\x00\x01"
            + len(message).to_bytes(4, "big") + message)
    reply = fetch(APPLE_URL, body, "application/x-www-form-urlencoded", APPLE_AGENT)
    found = {}
    for field, router in _fields(reply[10:]):
        if field != 2:
            continue
        values = dict(_fields(router))
        # Apple drops leading zeros from each octet.
        bssid = ":".join(part.zfill(2) for part in values[1].decode("ascii").lower().split(":"))
        position = dict(_fields(values.get(2, b"")))
        latitude, longitude = (
            (value - (1 << 64) if value >= 1 << 63 else value) / 1e8
            for value in (position.get(1, 0), position.get(2, 0)))
        # An unknown router is reported at -180, -180.
        if 1 in position and -90 <= latitude <= 90 and -180 < longitude <= 180:
            found[bssid] = {"latitude": latitude, "longitude": longitude}
    return found


def apple_position(aps):
    """Where most of these routers agree they are, with how many agreed."""
    try:
        known = apple_lookup([ap["bssid"] for ap in aps])
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, subprocess.SubprocessError):
        return None
    points = [known[ap["bssid"]] for ap in aps if ap["bssid"] in known]
    if not points:
        return None
    cluster = max(([q for q in points if distance_km(p, q) <= 1] for p in points), key=len)
    return dict(cluster[0], routers=len(cluster))


# ------------------------------------------------------------------ resolve
def wifi_position(evidence):
    """Ask where these fixed access points are. Returns lat/lon or None."""
    aps = landmarks(evidence)[:12]
    fix = beacondb_position(aps) if len(aps) >= 2 else None
    if fix is None and aps and apple_positioning_enabled():
        fix = apple_position(aps)
    return fix


def beacondb_position(aps):
    body = {"considerIp": False, "wifiAccessPoints": [
        {"macAddress": ap["bssid"], **({"signalStrength": ap["signal"]} if ap["signal"] is not None else {})} for ap in aps]}
    try:
        answer = json_request(BEACONDB_URL, body)
        if number(answer.get("accuracy", 0), 0, 1e7) > 20000:
            return None
        return {"latitude": number(answer["location"]["lat"], -90, 90),
                "longitude": number(answer["location"]["lng"], -180, 180)}
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return None


def _latin(name):
    """Drop the other scripts some map names carry after the Latin one."""
    words = [word for word in name.split()
             if all(not c.isalpha() or unicodedata.name(c, "").startswith("LATIN") for c in word)]
    return " ".join(words) or name


def reverse_geocode(point):
    """(town, country code) at these coordinates, sent rounded to about 1 km."""
    query = urlencode({"lat": f"{point['latitude']:.2f}", "lon": f"{point['longitude']:.2f}",
                       "radius": 10, "limit": 30, "osm_tag": "place", "lang": "en"})
    try:
        rows = []
        for feature in json_request(PHOTON_URL + "?" + query)["features"]:
            longitude, latitude = feature["geometry"]["coordinates"]
            there = {"latitude": number(latitude, -90, 90), "longitude": number(longitude, -180, 180)}
            rows.append((distance_km(point, there), feature["properties"]))
        rows.sort(key=lambda row: row[0])
        nearest = rows[0][1]
        # A town close by beats the villages and hamlets within it.
        town = next((p for km, p in rows if km <= 2 and p.get("osm_value") in ("city", "town")), None)
        name = (town["name"] if town else nearest.get("city")
                or next(p["name"] for _, p in rows
                        if p.get("name") and p.get("osm_value") not in ("house", "postcode")))
        name = re.sub(r" (City|Municipal) Council$", "", name)
        return text(_latin(name)), nearest["countrycode"]
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, StopIteration,
            subprocess.SubprocessError):
        return None


def _describe_fix(fix, beacons, ip, places, config_path):
    """(place, named) for a Wi-Fi fix, or (None, False) if it cannot be trusted."""
    point = {"latitude": fix["latitude"], "longitude": fix["longitude"]}
    nearby = [c for c in places + elsewhen_cities(config_path) if distance_km(c, point) <= 40]
    nearest = min(nearby, key=lambda c: distance_km(c, point), default=None)
    spot = None
    if nearest and distance_km(nearest, point) <= 3:
        spot = nearest["name"], nearest["country"]
    spot = spot or reverse_geocode(point) or (nearest and (nearest["name"], nearest["country"]))
    named = spot is not None
    if not named:
        code = beacons or (ip and ip["country"])
        spot = (country_name(code), code) if code else None
    if not spot:
        return None, False
    name, country = spot
    # A lone router may have been moved: it needs a second opinion on the country.
    if fix.get("routers") == 1 and country not in (beacons, ip and ip["country"]):
        return None, False

    zones = [row for row in _zone_rows() if row[0] == country]
    if nearest and nearest["country"] == country and nearest["timezone"]:
        timezone = nearest["timezone"]
    elif len(zones) == 1:
        timezone = zones[0][1]
    elif ip and ip["country"] == country and ip["timezone"]:
        timezone = ip["timezone"]
    elif zones:
        timezone = min(zones, key=lambda row: distance_km(point, {"latitude": row[2], "longitude": row[3]}))[1]
    else:
        return None, False
    try:
        return place({"name": name, "country": country, "timezone": timezone, **point}), named
    except ValueError:
        return None, False


def _tag(location, source, note, ip=None):
    return dict(location, source=source, note=note, ip_city=ip["name"] if ip else None,
                ip_country=ip["country"] if ip else None)


def _recognised(places, familiar, places_path, ip):
    # Being there again confirms the fix, which restarts the hold period.
    familiar["seen_at"] = time.time()
    places.remove(familiar)
    places.insert(0, familiar)
    save_places(places, places_path)
    return _tag(place(familiar), "wifi-known", "recognised nearby Wi-Fi", ip)


def resolve(wifi_positioning=True, places_path=None, config_path=None, evidence=None):
    """Best available location as a validated place plus `source` and `note`.

    Returns None only when no source can say anything (for example offline at
    an unfamiliar spot with no country beacons).
    """
    if not wifi_positioning:
        try:
            return _tag(place(json_request(GEO_URL)), "ip", "network location")
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            return None

    evidence = wifi_evidence() if evidence is None else evidence
    try:
        ip = place(json_request(GEO_URL))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        ip = None
    places = load_places(places_path)
    here = {ap["bssid"] for ap in landmarks(evidence)}
    familiar = max((p for p in places if p["wifi"]), key=lambda p: len(here & set(p["bssids"])), default=None)
    shared = len(here & set(familiar["bssids"])) if familiar else 0
    # Two routers already positioned here: no need to tell anyone about them again.
    if shared >= 2:
        return _recognised(places, familiar, places_path, ip)
    fix = wifi_position(evidence)
    if fix:
        located, named = _describe_fix(fix, evidence["country"], ip, places, config_path)
        if located:
            if named:
                remember_place(located, evidence, places_path)
            return _tag(located, "wifi-position", "Wi-Fi positioning", ip)
    if shared:
        return _recognised(places, familiar, places_path, ip)

    beacons = evidence["country"]
    tethered = evidence["metered"]
    # One misconfigured site must not overrule the IP location. A hotspot
    # (metered) is the exception: its own country code is what we want.
    if ip and beacons and ip["country"] != beacons and not tethered and country_makers(evidence["aps"], beacons) < 2:
        beacons = None
    held = held_place(places, here, beacons or (ip["country"] if ip and not tethered else None), time.time())
    if held:
        if anchor_hold(places, held, here):
            save_places(places, places_path)
        return _tag(place(held), "wifi-held", "last Wi-Fi fix", ip)
    contradicted = bool(ip and beacons and ip["country"] != beacons)

    if ip and not contradicted and not (tethered and beacons is None):
        if not tethered:
            remember_place(ip, path=places_path)
        return _tag(ip, "ip", "nearby Wi-Fi agrees" if beacons else "network location", ip)

    why = (f"IP says {ip['name']}, {ip['country']}; nearby Wi-Fi says {beacons}" if contradicted
           else "phone hotspot, IP location unconfirmed" if ip else "no network location")
    candidates = [p for p in places if beacons is None or p["country"] == beacons]
    overlap = max(candidates, key=lambda p: len(here & set(p["bssids"])), default=None)
    if overlap and here & set(overlap["bssids"]):
        return _tag(place(overlap), "wifi-known", "recognised nearby Wi-Fi · " + why, ip)

    if beacons:
        if candidates:
            return _tag(place(max(candidates, key=lambda p: (p["wifi"], p["seen_at"]))), "last-known",
                        "last trusted place in " + country_name(beacons) + " · " + why, ip)
        listed = next((c for c in elsewhen_cities(config_path) if c["country"] == beacons), None)
        if listed:
            return _tag(listed, "elsewhen", "your Elsewhen city in " + country_name(beacons) + " · " + why, ip)
        capital = principal_city(beacons)
        if capital:
            return _tag(capital, "country", "approximate, " + country_name(beacons) + " · " + why, ip)
    if ip:
        return _tag(ip, "ip-unverified", why, ip)
    return None


def _enabled(key):
    try:
        with SETTINGS_PATH.open("rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Oversized settings")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("Invalid settings")
        return data.get(key) is True
    except FileNotFoundError:
        return False


def wifi_positioning_enabled():
    return _enabled("wifi_positioning")


def apple_positioning_enabled():
    try:
        return _enabled("apple_positioning")
    except (OSError, ValueError):
        return False


def read_current():
    try:
        with CURRENT_PATH.open("rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Oversized location")
        return place(json.loads(raw))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def resolve_and_save(wifi_positioning):
    current = resolve(wifi_positioning=wifi_positioning)
    if current is None:
        return None
    saved = place(current)
    if saved["timezone"] is None:
        raise ValueError("Location has no timezone")
    CURRENT_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=CURRENT_PATH.parent, prefix=".ambient-location-", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(saved, handle, ensure_ascii=True, allow_nan=False)
        temporary.replace(CURRENT_PATH)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return current


if __name__ == "__main__":
    if "--detect" in sys.argv:
        # For the weather widget: detect, share with the clock, and print.
        current = resolve_and_save(wifi_positioning_enabled())
        if current is None:
            sys.exit(1)
        print(json.dumps({key: current[key] for key in ("name", "latitude", "longitude", "country")}))
        sys.exit(0)
    seen = wifi_evidence()
    print(json.dumps({"location": resolve(evidence=seen), "beacon_country": seen["country"],
                      "metered": seen["metered"], "access_points": len(seen["aps"]),
                      "landmarks": len(landmarks(seen))}, indent=2), file=sys.stdout)
