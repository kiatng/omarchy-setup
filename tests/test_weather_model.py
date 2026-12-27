import json
from pathlib import Path
import shutil
import subprocess
import unittest


MODEL = Path(__file__).resolve().parents[1] / "config/omarchy/plugins/kiat.weather/Model.js"


@unittest.skipUnless(shutil.which("node"), "Node.js is needed to exercise the QML JavaScript model")
class ForecastDayTests(unittest.TestCase):
    def test_today_is_the_date_at_the_location_not_on_the_pc(self):
        script = r"""
const model = require(process.argv[1]);
const dates = ["2030-03-10", "2030-03-11", "2030-03-12", "2030-03-13"];
const report = {weather: dates.slice(0, 3).map(date => ({date}))};
// 19:45 UTC on the 10th, while a PC at UTC+8 already reads the 11th.
const now = Date.UTC(2030, 2, 10, 19, 45);
const next = (wttr, daily) => model.buildForecastDays(
    wttr, daily, model.forecastToday(wttr, daily, now, "2030-03-11")).map(day => day.date);
const daily = offset => ({utc_offset_seconds: offset, daily: {time: dates}});
console.log(JSON.stringify({
    behind: next(report, daily(0)),
    ahead: next(report, daily(8 * 3600)),
    wttrOnly: next(report, null),
    nothing: model.forecastToday(null, null, now, "2030-03-11")
}));
"""
        result = subprocess.run(
            ["node", "-e", script, str(MODEL)], check=True, capture_output=True, text=True
        )
        data = json.loads(result.stdout)
        self.assertEqual(data["behind"], ["2030-03-11", "2030-03-12", "2030-03-13"])
        self.assertEqual(data["ahead"], ["2030-03-12", "2030-03-13"])
        self.assertEqual(data["wttrOnly"], ["2030-03-11", "2030-03-12"])
        self.assertEqual(data["nothing"], "2030-03-11")


@unittest.skipUnless(shutil.which("node"), "Node.js is needed to exercise the QML JavaScript model")
class LocationUnitTests(unittest.TestCase):
    def test_units_follow_the_place_and_off_globe_coordinates_are_ignored(self):
        script = r"""
const model = require(process.argv[1]);
const units = code => model.shouldUseImperial("", "en_US.UTF-8", model.parseLocationFile(
    JSON.stringify({name: "x", latitude: 1, longitude: 2, country: code})).country);
const found = model.parseGeocodingResults(JSON.stringify(
    {results: [{name: "x", latitude: 1, longitude: 2, country_code: "lr"}]}));
console.log(JSON.stringify({
    metricPlace: units("ma"),
    imperialPlace: units("LR"),
    picked: model.locationCommit("x", found, 0).country,
    offGlobe: model.parseLocationFile('{"latitude": 91, "longitude": 2}').latitude,
    spanishUS: model.localeUsesImperial("es_US.UTF-8"),
    measurement: model.measurementLocale("", "en_DK.UTF-8", "en_US.UTF-8")
}));
"""
        result = subprocess.run(
            ["node", "-e", script, str(MODEL)], check=True, capture_output=True, text=True
        )
        self.assertEqual(json.loads(result.stdout), {
            "metricPlace": False,
            "imperialPlace": True,
            "picked": "LR",
            "offGlobe": None,
            "spanishUS": True,
            "measurement": "en_DK.UTF-8",
        })


if __name__ == "__main__":
    unittest.main()
