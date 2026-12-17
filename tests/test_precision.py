"""The numbers the page publishes are rounded to a fixed precision.

`daily.py` prints probabilities with `round(p, 3)` and the page turns them into a
percentage with one decimal. Levels are whole index points, because `close_levels`
rounds them. These tests pin that precision so a change in the arithmetic cannot
quietly start publishing more digits than the page was built to show.
"""

import json
import math
import unittest
from pathlib import Path

import numpy as np

import model

ROOT = Path(__file__).resolve().parent.parent
PAGE_DATA = ROOT / "web" / "data" / "nifty.json"

PROBABILITY_KEYS = ("p_fall1", "p_up", "normal_p_fall1", "normal_p_up")


def published(value):
    """What the page shows for a probability: one decimal place of a percentage."""
    percent = round(value * 1000) / 10
    return int(percent) if float(percent).is_integer() else percent


class PublishedPrecision(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(PAGE_DATA.read_text())

    def test_probabilities_are_published_to_three_decimals(self):
        for key in PROBABILITY_KEYS:
            value = self.data[key]
            self.assertAlmostEqual(value, round(value, 3), places=12, msg=key)
            # More than three decimals would mean the rounding step was dropped.
            self.assertLess(len(repr(value).split(".")[-1]), 4, f"{key} carries more precision than published")

    def test_probabilities_are_real_probabilities(self):
        for key in PROBABILITY_KEYS:
            self.assertGreaterEqual(self.data[key], 0.0, key)
            self.assertLessEqual(self.data[key], 1.0, key)

    def test_levels_are_whole_index_points(self):
        for label, value in self.data["levels"].items():
            self.assertIsInstance(value, int, f"level {label} is not a whole number of points")
            self.assertGreater(value, 0, label)

    def test_close_levels_returns_whole_points(self):
        levels = model.close_levels(25931.5, 14.97, np.array([-1.8, -0.6, 0.0, 0.6, 1.9]))
        for value in levels:
            self.assertIsInstance(value, int)
            self.assertEqual(value, round(value))

    def test_close_levels_rounds_the_way_the_page_expects(self):
        # One sigma move on a 25,000 close at 15 VIX is about 236 points, so the
        # rounded levels must be integers within a point of the unrounded value.
        last, vix = 25000.0, 15.0
        sigma = vix / 100 / math.sqrt(252)
        quantiles = np.array([-2.0, 0.0, 2.0])
        levels = model.close_levels(last, vix, quantiles)
        for z, level in zip(quantiles, levels, strict=False):
            exact = last * math.exp(z * sigma)
            self.assertLessEqual(abs(level - exact), 0.5 + 1e-9)
            self.assertEqual(level, round(exact))

    def test_the_median_level_is_the_close_itself(self):
        # A zero quantile is a zero move, so the 50% level must be the last close.
        self.assertEqual(model.close_levels(25931.5, 14.97, np.array([0.0]))[0], 25932)


class PagePercentage(unittest.TestCase):
    """The page's own formatting rule, mirrored so the contract is written down."""

    def test_one_decimal_place_and_no_trailing_zero(self):
        self.assertEqual(published(0.124), 12.4)
        self.assertEqual(published(0.44), 44)
        self.assertEqual(published(0.125), 12.5)
        self.assertEqual(published(0.1), 10)

    def test_every_published_probability_formats_to_something_readable(self):
        data = json.loads(PAGE_DATA.read_text())
        for key in PROBABILITY_KEYS:
            shown = published(data[key])
            self.assertTrue(0 <= float(shown) <= 100, f"{key} formats to {shown}")


if __name__ == "__main__":
    unittest.main()
