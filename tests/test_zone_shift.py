from datetime import datetime, timezone
import importlib.util
from pathlib import Path
import unittest
from zoneinfo import ZoneInfo

PATH = Path(__file__).resolve().parents[1] / "config/omarchy/plugins/kiat.agents/zone_shift.py"
spec = importlib.util.spec_from_file_location("zone_shift", PATH)
zone_shift = importlib.util.module_from_spec(spec)
spec.loader.exec_module(zone_shift)
NOW = datetime(2026, 1, 1, 12, 30, tzinfo=timezone.utc)


class ZoneShiftTests(unittest.TestCase):
  def test_shift_is_relative_to_the_computer_zone(self):
    spans = zone_shift.spans(ZoneInfo("Asia/Tokyo"), NOW, ZoneInfo("Asia/Kuala_Lumpur"))
    self.assertEqual([span[1:] for span in spans], [[3600, 32400]])

  def test_daylight_saving_starts_a_new_span(self):
    spans = zone_shift.spans(ZoneInfo("Europe/London"), NOW, ZoneInfo("UTC"), days=120)
    self.assertEqual([span[1:] for span in spans], [[0, 0], [3600, 3600]])
    self.assertEqual(spans[1][0], int(datetime(2026, 3, 29, 1, tzinfo=timezone.utc).timestamp()))


if __name__ == "__main__":
  unittest.main()
