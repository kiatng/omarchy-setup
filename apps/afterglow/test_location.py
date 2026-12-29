import json
import importlib.util
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import location

LONDON = {"name": "London", "latitude": 51.5, "longitude": -0.12, "country": "GB", "timezone": "Europe/London"}
PARIS = {"name": "Paris", "latitude": 48.85, "longitude": 2.35, "country": "FR", "timezone": "Europe/Paris"}
CAMBRIDGE = {"location": {"lat": 52.2, "lng": 0.12}, "accuracy": 40}
ONE_ROUTER = ("00:00:5e:00:53:01",)
TOWN = {"name": "Cambridge", "latitude": 52.2, "longitude": 0.12, "country": "GB", "timezone": "Europe/London"}
CAMP, ELSEWHERE = ("00:00:5e:00:53:11",), ("00:00:5e:00:53:21",)


def spot(latitude, longitude, name, kind="town", country="GB", **extra):
    return {"geometry": {"coordinates": [longitude, latitude]},
            "properties": dict(extra, name=name, osm_value=kind, countrycode=country)}


def apple_reply(routers):
    """A reply in Apple's format from {bssid as Apple writes it: (lat, lon)}."""
    def field(number, payload):
        return location._varint(number << 3 | 2) + location._varint(len(payload)) + payload

    def integer(number, value):
        return location._varint(number << 3) + location._varint(int(value * 1e8) & (1 << 64) - 1)

    return b"\x00" * 10 + b"".join(
        field(2, field(1, bssid.encode()) + field(2, integer(1, lat) + integer(2, lon)))
        for bssid, (lat, lon) in routers.items())


SCAN = """BSS 02:00:00:00:00:01(on wlan0) -- associated
\tfreq: 2462.0
\tsignal: -35.00 dBm
\tlast seen: 4601 ms ago
\tSSID: phone
\tCountry: FR\tEnvironment: bogus
BSS 00:00:5e:00:53:01(on wlan0)
\tfreq: 2412.0
\tsignal: -52.00 dBm
\tlast seen: 800 ms ago
\tSSID: cafe \x1b[31m
BSS 00:00:5e:00:53:02(on wlan0)
\tsignal: -70.00 dBm
\tlast seen: 900 ms ago
\tCountry: FR\tEnvironment: Indoor/Outdoor
BSS 00:00:5e:00:53:03(on wlan0)
\tsignal: garbage
\tlast seen: 999999 ms ago
\tCountry: US\tEnvironment: Indoor
"""


def evidence(country="FR", metered=True, bssids=("00:00:5e:00:53:01", "00:00:5e:00:53:02")):
    aps = [{"bssid": b, "associated": False, "signal": -60, "frequency": 2412, "country": country, "age_ms": 500} for b in bssids]
    return {"aps": aps, "country": country, "metered": metered, "interface": "wlan0"}


class LocationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.places = Path(self.directory.name) / "places.json"
        self.config = Path(self.directory.name) / "shell.json"
        self.settings = Path(self.directory.name) / "settings.json"
        isolated = patch.object(location, "SETTINGS_PATH", self.settings)
        isolated.start()
        self.addCleanup(isolated.stop)
        self.config.write_text(json.dumps({"bar": {"layout": {"centerEnd": [{"id": "omarchy.elsewhen", "cities": [
            {"name": "Paris", "zone": "Europe/Paris", "lat": 48.85, "lon": 2.35},
            {"name": "London", "zone": "Europe/London"},
            {"name": "<b>Bad</b>", "zone": "../etc/passwd", "lat": 1, "lon": 1}]}]}}}))

    def resolve(self, ip, seen, **options):
        effect = [ip, OSError("positioning unavailable")] if isinstance(ip, dict) else OSError("offline")
        with patch.object(location, "json_request", side_effect=effect) as request:
            result = location.resolve(places_path=self.places, config_path=self.config, evidence=seen,
                                      wifi_positioning=options.get("wifi_positioning", True))
        self.requests = request.call_count
        return result

    def locate(self, seen, *answers):
        with patch.object(location, "json_request", side_effect=list(answers)) as request:
            result = location.resolve(places_path=self.places, config_path=self.config, evidence=seen)
        self.requests = request.call_count
        return result

    def test_scan_parsing_votes_on_fresh_beacons_only(self):
        aps = location.parse_scan(SCAN)
        self.assertEqual(len(aps), 4)
        self.assertEqual(aps[0]["signal"], -35)
        self.assertTrue(aps[0]["associated"])
        self.assertIsNone(aps[3]["signal"])
        self.assertEqual(location.beacon_country(aps), "FR")  # the stale US beacon has no vote
        self.assertIsNone(location.beacon_country(aps[1:2]))

    def test_roaming_hotspot_contradiction_uses_radio_country_not_ip_city(self):
        result = self.resolve(LONDON, evidence("FR"))
        self.assertEqual((result["name"], result["country"], result["timezone"]), ("Paris", "FR", "Europe/Paris"))
        self.assertEqual(result["source"], "elsewhen")
        self.assertIn("IP says London, GB; nearby Wi-Fi says FR", result["note"])
        self.assertFalse(self.places.exists())  # an untrusted reading is never remembered

    def test_wifi_fix_beats_an_ip_city_in_the_right_country_and_is_recognised_later(self):
        self.resolve(LONDON, evidence("GB", metered=False))  # nothing positions these routers yet
        self.assertEqual(location.load_places(self.places)[0]["bssids"], [])

        result = self.locate(evidence("GB", metered=False), LONDON, CAMBRIDGE,
                             {"features": [spot(52.2, 0.12, "Cambridge")]})
        self.assertEqual((result["name"], result["source"], result["latitude"]), ("Cambridge", "wifi-position", 52.2))

        later = self.locate(evidence("GB"), LONDON)
        self.assertEqual((later["name"], later["source"]), ("Cambridge", "wifi-known"))
        self.assertEqual(self.requests, 1)  # only the IP lookup: the routers are not sent again

    def test_newly_positioned_routers_leave_the_place_they_were_filed_under(self):
        location.remember_place(LONDON, evidence("GB", metered=False), self.places)
        location.remember_place(PARIS, evidence("FR", metered=False), self.places)
        filed = {p["name"]: p["bssids"] for p in location.load_places(self.places)}
        self.assertEqual(filed["London"], [])
        self.assertEqual(len(filed["Paris"]), 2)

    def test_trusted_ip_city_is_remembered_without_claiming_routers(self):
        first = self.resolve(PARIS, evidence("FR", metered=False))
        self.assertEqual(first["source"], "ip")
        later = self.resolve(LONDON, evidence("FR"))
        self.assertEqual((later["name"], later["source"]), ("Paris", "last-known"))

    def test_agreeing_country_trusts_ip_even_on_hotspot_without_remembering(self):
        result = self.resolve(LONDON, evidence("GB"))
        self.assertEqual((result["name"], result["source"]), ("London", "ip"))
        self.assertFalse(self.places.exists())

    def test_unmetered_wifi_needs_two_router_makers_to_overrule_ip(self):
        one_maker = ("00:00:5e:00:53:01", "00:00:5e:00:53:02")
        result = self.resolve(LONDON, evidence("US", metered=False, bssids=one_maker))
        self.assertEqual((result["name"], result["source"]), ("London", "ip"))
        two_makers = ("00:00:5e:00:53:01", "11:22:33:44:55:66")
        result = self.resolve(LONDON, evidence("US", metered=False, bssids=two_makers))
        self.assertNotEqual(result["source"], "ip")

    def test_unknown_country_falls_back_to_tz_table_city(self):
        result = self.resolve(LONDON, evidence("JP"))
        self.assertEqual((result["name"], result["country"], result["source"]), ("Tokyo", "JP", "country"))

    def test_hotspot_without_beacons_marks_ip_unverified(self):
        result = self.resolve(LONDON, evidence(None))
        self.assertEqual(result["source"], "ip-unverified")

    def fix(self, days_ago):
        location.remember_place(TOWN, evidence("GB", metered=False), self.places, now=time.time() - days_ago * 86400)

    def age_fix(self, days_ago):
        places = location.load_places(self.places)
        next(p for p in places if p["wifi"])["seen_at"] = time.time() - days_ago * 86400
        location.save_places(places, self.places)

    def at(self, routers, ip=LONDON, country="GB"):
        result = self.resolve(ip, evidence(country, metered=False, bssids=routers))
        return result["name"], result["source"]

    def test_unknown_routers_keep_the_last_wifi_fix_and_anchor_it_to_one_site(self):
        self.fix(days_ago=2)
        self.assertEqual(self.at(CAMP), ("Cambridge", "wifi-held"))
        self.assertEqual(self.at(ELSEWHERE), ("Cambridge", "wifi-held"))
        self.age_fix(days_ago=4)
        self.assertEqual(self.at(CAMP), ("Cambridge", "wifi-held"))
        self.assertEqual(self.at(ELSEWHERE), ("London", "ip"))

        self.fix(days_ago=2)  # a new fix lets the next unknown site take the anchor
        self.at(ELSEWHERE)
        self.age_fix(days_ago=4)
        self.assertEqual(self.at(ELSEWHERE), ("Cambridge", "wifi-held"))

    def test_an_old_fix_or_one_from_another_country_is_not_held(self):
        self.fix(days_ago=4)
        self.assertEqual(self.at(CAMP), ("London", "ip"))
        self.fix(days_ago=0)
        self.assertEqual(self.at(CAMP, ip=PARIS, country=None), ("Paris", "ip"))

    def test_recognising_a_place_restarts_its_hold(self):
        self.fix(days_ago=4)
        self.assertEqual(self.resolve(LONDON, evidence("GB", metered=False))["source"], "wifi-known")
        self.assertEqual(self.at(CAMP), ("Cambridge", "wifi-held"))

    def test_country_fallback_prefers_a_wifi_fix_to_a_newer_ip_city(self):
        self.fix(days_ago=4)
        location.remember_place(LONDON, path=self.places)
        result = self.resolve(PARIS, evidence("GB", bssids=CAMP))
        self.assertEqual((result["name"], result["source"]), ("Cambridge", "last-known"))

    def test_offline_recognises_known_wifi_and_otherwise_admits_ignorance(self):
        location.remember_place(PARIS, evidence("FR", metered=False), self.places)
        self.assertEqual(self.resolve(None, evidence(None, bssids=ONE_ROUTER))["source"], "wifi-known")
        self.places.unlink()
        self.assertIsNone(self.resolve(None, evidence(None)))

    def test_randomised_and_hotspot_addresses_are_not_landmarks_or_sent(self):
        seen = evidence("FR", bssids=("02:00:00:00:00:01", "00:00:5e:00:53:01", "00:00:5e:00:53:02"))
        self.assertEqual([ap["bssid"] for ap in location.landmarks(seen)], ["00:00:5e:00:53:01", "00:00:5e:00:53:02"])
        with patch.object(location, "json_request", return_value={"location": {"lat": 48.85, "lng": 2.35}, "accuracy": 80}) as request:
            fix = location.wifi_position(seen)
        self.assertEqual(fix, {"latitude": 48.85, "longitude": 2.35})
        url, body = request.call_args.args
        self.assertEqual(url, location.BEACONDB_URL)
        self.assertFalse(body["considerIp"])
        self.assertNotIn("02:00:00:00:00:01", json.dumps(body))

    def test_wifi_positioning_names_the_nearest_known_city(self):
        with patch.object(location, "json_request", side_effect=[LONDON, {"location": {"lat": 48.85, "lng": 2.35}, "accuracy": 80}]):
            result = location.resolve(places_path=self.places, config_path=self.config, evidence=evidence("FR"))
        self.assertEqual((result["name"], result["source"], result["latitude"]), ("Paris", "wifi-position", 48.85))

    def test_wifi_fix_without_known_city_uses_a_single_country_timezone(self):
        fix = {"location": {"lat": 48.85, "lng": 2.35}, "accuracy": 80}
        named = {"features": [spot(48.85, 2.35, "Paris", country="FR")]}
        with patch.object(location, "elsewhen_cities", return_value=[]), \
             patch.object(location, "_zone_rows", return_value=[("FR", "Europe/Paris", 48.85, 2.35)]):
            result = self.locate(evidence("FR"), LONDON, fix, named)
            self.assertEqual((result["name"], result["source"], result["timezone"]),
                             ("Paris", "wifi-position", "Europe/Paris"))
            self.places.unlink()
            unnamed = self.locate(evidence("FR"), LONDON, fix, OSError("no map"))
        self.assertEqual((unnamed["name"], unnamed["latitude"]), ("France", 48.85))
        self.assertFalse(self.places.exists())  # ask for the name again next time

    def test_naming_prefers_a_town_to_the_villages_beside_it(self):
        point = {"latitude": 51.50123, "longitude": -0.12456}
        village = spot(51.502, -0.124, "Hamlet", "village", city="District")
        town = spot(51.505, -0.124, "Townsville \u2d5c", "town")
        with patch.object(location, "json_request", return_value={"features": [town, village]}) as request:
            self.assertEqual(location.reverse_geocode(point), ("Townsville", "GB"))
        self.assertIn("lat=51.50&lon=-0.12", request.call_args.args[0])  # only about 1 km precise
        with patch.object(location, "json_request", return_value={"features": [village]}):
            self.assertEqual(location.reverse_geocode(point), ("District", "GB"))

    def test_apple_is_asked_only_when_enabled_and_one_router_is_enough(self):
        seen = evidence("GB", bssids=("02:00:00:00:00:01",) + ONE_ROUTER)
        with patch.object(location, "fetch") as fetch:
            self.assertIsNone(location.wifi_position(seen))
        fetch.assert_not_called()

        self.settings.write_text(json.dumps({"apple_positioning": True}))
        reply = apple_reply({"0:0:5e:0:53:1": (51.51, -0.13), "0:0:5e:0:53:9": (-180, -180)})
        with patch.object(location, "fetch", return_value=reply) as fetch:
            self.assertEqual(location.wifi_position(seen), {"latitude": 51.51, "longitude": -0.13, "routers": 1})
        url, body = fetch.call_args.args[:2]
        self.assertEqual(url, location.APPLE_URL)
        self.assertIn(b"00:00:5e:00:53:01", body)
        self.assertNotIn(b"02:00:00:00:00:01", body)
        for broken in (b"", b"\x00" * 10 + b"\x12\xff", OSError("offline")):
            with patch.object(location, "fetch", side_effect=[broken]):
                self.assertIsNone(location.wifi_position(seen))

    def test_a_lone_router_from_an_unexpected_country_is_not_believed(self):
        self.settings.write_text(json.dumps({"apple_positioning": True}))
        reply = apple_reply({"0:0:5e:0:53:1": (48.85, 2.35)})
        with patch.object(location, "fetch", return_value=reply):
            result = self.locate(evidence("GB", metered=False, bssids=ONE_ROUTER), LONDON)
        self.assertEqual((result["name"], result["source"]), ("London", "ip"))

    def test_wifi_positioning_can_be_disabled_and_beacondb_needs_two_landmarks(self):
        result = self.resolve(LONDON, evidence("FR"), wifi_positioning=False)
        self.assertEqual((result["name"], result["source"]), ("London", "ip"))
        self.assertEqual(self.requests, 1)
        with patch.object(location, "json_request") as request:
            self.assertIsNone(location.wifi_position(evidence("FR", bssids=("00:00:5e:00:53:01",))))
        request.assert_not_called()

    def test_ip_mode_does_not_read_wifi_evidence(self):
        with patch.object(location, "json_request", return_value=LONDON), \
             patch.object(location, "wifi_evidence", side_effect=AssertionError("Wi-Fi must not be read")):
            result = location.resolve(wifi_positioning=False)
        self.assertEqual((result["name"], result["source"]), ("London", "ip"))

    def test_shared_location_is_only_replaced_by_a_valid_fix(self):
        current = Path(self.directory.name) / "current.json"
        with patch.object(location, "CURRENT_PATH", current), patch.object(location, "resolve", return_value=PARIS):
            location.resolve_and_save(False)
            self.assertEqual(location.read_current(), PARIS)
            with patch.object(location, "resolve", return_value=None):
                self.assertIsNone(location.resolve_and_save(False))
            self.assertEqual(location.read_current(), PARIS)
            self.assertEqual(current.stat().st_mode & 0o777, 0o600)

    def test_clock_reads_the_location_saved_for_afterglow(self):
        clock_path = Path(__file__).resolve().parents[2] / "config/omarchy/plugins/kiat.clock/clock.py"
        spec = importlib.util.spec_from_file_location("shared_clock_test", clock_path)
        clock = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(clock)
        current = Path(self.directory.name) / "current.json"
        with patch.object(location, "CURRENT_PATH", current), patch.object(location, "resolve", return_value=PARIS):
            location.resolve_and_save(False)
            self.assertEqual(clock.read_location(), ("Europe/Paris", "Paris"))
            with patch.object(location, "wifi_positioning_enabled", return_value=False):
                self.assertEqual(clock.detect_zone(), ("Europe/Paris", "Paris"))

    def test_corrupt_places_file_is_ignored(self):
        for raw in ("garbage", json.dumps({"places": [{"name": "X"}, 7]}), "x" * (location.MAX_BYTES + 1)):
            self.places.write_text(raw)
            self.assertEqual(location.load_places(self.places), [])

    def test_malformed_elsewhen_entries_are_skipped(self):
        cities = location.elsewhen_cities(self.config)
        self.assertEqual([c["name"] for c in cities], ["Paris"])
        self.assertEqual(location.elsewhen_cities(Path(self.directory.name) / "missing.json"), [])


if __name__ == "__main__":
    unittest.main()
