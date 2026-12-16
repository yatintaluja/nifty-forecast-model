"""The page must never present an old or missing forecast as if it were today's.

This is the test the whole file exists for: if a run does not land, or lands and then
the session passes, the reader has to be told. The scenarios below pin each way that
can happen: an explicit stale_after that has passed, a file from before stale_after
existed (the weekday fallback), a data file that is not there at all, and an evening
run that is only preliminary.
"""

import unittest
from datetime import datetime

from playwright.sync_api import sync_playwright

from _support import Site, fixture, open_page

# 2026-12-15 08:00 IST: after the fresh fixture's close, before its stale_after.
BEFORE_CUTOFF = int(datetime.fromisoformat("2026-12-15T08:00:00+05:30").timestamp() * 1000)
# 2026-12-12 12:00 IST: well past both the explicit and the fallback cutoffs.
AFTER_CUTOFF = int(datetime.fromisoformat("2026-12-12T12:00:00+05:30").timestamp() * 1000)


class StaleGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def render(self, data=None, drop_data=False, raw=None, now_ms=BEFORE_CUTOFF, width=390, height=844):
        site = Site(data=data, drop_data=drop_data, raw=raw)
        self.addCleanup(site.close)
        context, page = open_page(self.browser, site.url, now_ms=now_ms, width=width, height=height)
        self.addCleanup(context.close)
        return page

    def test_a_fresh_run_shows_no_stale_warning(self):
        page = self.render(data=fixture("fresh.json"), now_ms=BEFORE_CUTOFF)
        self.assertFalse(page.is_visible("#stale"), "a fresh file should not be marked stale")
        self.assertEqual(page.inner_text("#stale"), "")

    def test_a_run_past_its_cutoff_is_marked_stale(self):
        page = self.render(data=fixture("stale.json"), now_ms=AFTER_CUTOFF)
        self.assertTrue(page.is_visible("#stale"), "an old forecast was shown as if it were current")
        message = page.inner_text("#stale")
        self.assertIn("Stale", message)
        self.assertIn("2026-12-10", message, "the warning should name the session the numbers are for")

    def test_a_file_without_stale_after_still_goes_stale_by_its_date(self):
        # The fallback rule: the next weekday after the close, at 17:00 IST.
        data = fixture("legacy_no_stale_after.json")
        page = self.render(data=data, now_ms=AFTER_CUTOFF)
        self.assertTrue(page.is_visible("#stale"), "the weekday fallback did not fire")

        fresh_moment = int(datetime.fromisoformat("2026-12-11T12:00:00+05:30").timestamp() * 1000)
        page = self.render(data=data, now_ms=fresh_moment)
        self.assertFalse(page.is_visible("#stale"), "the fallback fired a day early")

    def test_a_missing_forecast_is_not_shown_as_numbers(self):
        page = self.render(drop_data=True, now_ms=BEFORE_CUTOFF)
        message = page.inner_text("#asof")
        self.assertIn("not available", message, "a missing data file should be said out loud")
        for selector in ("#pfall", "#pup"):
            self.assertEqual(page.inner_text(selector), "-", f"{selector} should be empty, not a number")
        self.assertEqual(page.query_selector_all("#levels tr"), [], "no levels should be invented")

    def test_a_corrupt_data_file_is_not_shown_as_numbers(self):
        page = self.render(raw='{"generated_at": "2026-12-14T13:34:00+05:30", ', now_ms=BEFORE_CUTOFF)
        self.assertIn("not available", page.inner_text("#asof"))
        for selector in ("#pfall", "#pup"):
            self.assertEqual(page.inner_text(selector), "-")
        self.assertNotIn("undefined", page.inner_text("body"))

    def test_an_evening_run_is_marked_preliminary(self):
        page = self.render(data=fixture("evening.json"), now_ms=BEFORE_CUTOFF)
        self.assertTrue(page.is_visible("#prelim"), "the evening run should say it is preliminary")
        self.assertTrue(page.is_visible("#chip"))
        # The chip is styled uppercase, so compare without case.
        self.assertIn("preliminary", page.inner_text("#chip").lower())
        self.assertIn("2026-12-10", page.inner_text("#prelimtext"))

    def test_a_morning_run_is_not_marked_preliminary(self):
        page = self.render(data=fixture("fresh.json"), now_ms=BEFORE_CUTOFF)
        self.assertFalse(page.is_visible("#prelim"))
        self.assertFalse(page.is_visible("#chip"))
        self.assertIn("Model run for the session after the", page.inner_text("#asof"))


if __name__ == "__main__":
    unittest.main()
