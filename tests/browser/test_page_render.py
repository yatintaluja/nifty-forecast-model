"""The page, rendered in a real browser at both widths it is read at.

These tests check what a reader sees: the date the run is for, the two probabilities,
the five levels, and that nothing reads `undefined` or `NaN`. The data file is swapped
for a fixture with a known date so the expectations do not depend on the day the tests
run, and one test uses the real published file to make sure the page handles it too.
"""

import unittest
from datetime import datetime

from playwright.sync_api import sync_playwright

from _support import Site, fixture, open_page

WIDTHS = {"desktop": (1440, 900), "phone": (390, 844)}

# A moment that is fresh for the fixture below (stale_after is 2026-12-15T09:15 IST).
NOW = int(datetime.fromisoformat("2026-12-15T08:00:00+05:30").timestamp() * 1000)


class PageRenders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def render(self, data=None, drop_data=False, now_ms=NOW, width=1440, height=900):
        site = Site(data=data, drop_data=drop_data)
        self.addCleanup(site.close)
        context, page = open_page(self.browser, site.url, now_ms=now_ms, width=width, height=height)
        self.addCleanup(context.close)
        return page

    def test_renders_the_fixture_at_both_widths(self):
        data = fixture("fresh.json")
        for label, (width, height) in WIDTHS.items():
            with self.subTest(width=label):
                page = self.render(data=data, width=width, height=height)
                expected_date = data["asof_close_date"]
                spot = page.evaluate("(v) => new Intl.NumberFormat('en-IN').format(v)", data["spot"])

                asof = page.inner_text("#asof")
                self.assertIn(expected_date, asof, "the run date should be on the page")
                self.assertIn(spot, asof, "the close the model ran on should be on the page")
                self.assertIn(str(data["vix"]), asof)

                self.assertEqual(page.inner_text("#pfall"), "12.4%")
                self.assertEqual(page.inner_text("#pup"), "44%")
                self.assertIn("14%", page.inner_text("#pfallnote"))
                self.assertIn("53%", page.inner_text("#pupnote"))

                rows = page.eval_on_selector_all("#levels tr", "els => els.map(e => e.innerText)")
                self.assertEqual(len(rows), 5, "all five levels should be listed")
                for level in data["levels"].values():
                    shown = page.evaluate("(v) => new Intl.NumberFormat('en-IN').format(v)", level)
                    self.assertTrue(
                        any(shown in row for row in rows),
                        f"level {shown} is missing from the table",
                    )

    def test_no_undefined_or_nan_reaches_the_reader(self):
        for label, (width, height) in WIDTHS.items():
            with self.subTest(width=label):
                page = self.render(data=fixture("fresh.json"), width=width, height=height)
                text = page.inner_text("body")
                for bad in ("undefined", "NaN", "null", "[object Object]"):
                    self.assertNotIn(bad, text, f"{bad} rendered at {label} width")

    def test_the_alert_line_follows_the_probability(self):
        quiet = self.render(data=fixture("fresh.json"))
        self.assertIn("No alert", quiet.inner_text("#alertline"))

        loud = dict(fixture("fresh.json"))
        loud.update({"p_fall1": 0.31, "alert": True})
        page = self.render(data=loud)
        self.assertIn("raised its alert", page.inner_text("#alertline"))

    def test_the_page_does_not_scroll_sideways_on_a_phone(self):
        page = self.render(data=fixture("fresh.json"), width=390, height=844)
        overflow = page.evaluate(
            "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
        )
        self.assertLessEqual(overflow, 1, "the page scrolls sideways at 390px")

    def test_the_real_published_file_renders(self):
        # No fixture here: this is the file the repository actually ships. Only the
        # date-independent facts are asserted, so the test stays true as the data is
        # refreshed.
        page = self.render()
        text = page.inner_text("body")
        for bad in ("undefined", "NaN", "[object Object]"):
            self.assertNotIn(bad, text)
        asof = page.inner_text("#asof")
        self.assertRegex(asof, r"\d{4}-\d{2}-\d{2}", "the run date should be shown")
        self.assertRegex(page.inner_text("#pfall"), r"^\d+(\.\d)?%$")
        self.assertRegex(page.inner_text("#pup"), r"^\d+(\.\d)?%$")
        self.assertEqual(len(page.query_selector_all("#levels tr")), 5)

    def test_the_title_says_what_the_page_is(self):
        page = self.render(data=fixture("fresh.json"))
        self.assertIn("Nifty", page.title())


if __name__ == "__main__":
    unittest.main()
