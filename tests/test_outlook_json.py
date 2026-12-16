"""The outlook page reads one file. If that file stops matching what the page expects,
the page shows nothing useful, so the shape is checked here.
"""

import json
import unittest
from datetime import date, datetime
from pathlib import Path

PAGE_DATA = Path(__file__).resolve().parent.parent / "web" / "data" / "nifty.json"


class OutlookJson(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(PAGE_DATA.read_text())

    def test_required_keys_are_present(self):
        for key in ("generated_at", "mode", "asof_close_date", "spot", "vix", "p_fall1",
                    "p_up", "normal_p_fall1", "normal_p_up", "alert", "levels", "source"):
            self.assertIn(key, self.data)

    def test_probabilities_are_probabilities(self):
        for key in ("p_fall1", "p_up", "normal_p_fall1", "normal_p_up"):
            value = self.data[key]
            self.assertIsInstance(value, (int, float))
            self.assertGreaterEqual(value, 0.0, key)
            self.assertLessEqual(value, 1.0, key)

    def test_levels_are_five_ascending_numbers(self):
        levels = self.data["levels"]
        self.assertEqual(sorted(levels, key=int), ["5", "25", "50", "75", "95"])
        values = [levels[k] for k in ("5", "25", "50", "75", "95")]
        self.assertEqual(values, sorted(values), "levels should run from the lowest to the highest")
        for value in values:
            self.assertIsInstance(value, (int, float))

    def test_the_median_level_sits_near_spot(self):
        # The 50% level is the middle of the distribution, so it should be within a few
        # percent of the close the model ran on. A wider gap means the file is stale or
        # the levels were written by something else.
        spot = self.data["spot"]
        median = self.data["levels"]["50"]
        self.assertLess(abs(median / spot - 1), 0.05)

    def test_dates_parse(self):
        datetime.fromisoformat(self.data["generated_at"])
        date.fromisoformat(self.data["asof_close_date"])
        self.assertIn(self.data["mode"], ("morning", "evening"))


if __name__ == "__main__":
    unittest.main()
