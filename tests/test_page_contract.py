"""The page reads one JSON file and nothing else.

These tests read the page's own script, work out which fields it touches, and then
check the published file against that list. The point is that the list cannot drift:
if the page starts reading a new field, this test fails until the file carries it.
"""

import json
import re
import unittest
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "web" / "index.html"
PAGE_DATA = ROOT / "web" / "data" / "nifty.json"

# Fields the page reads off the response object, as `d.name` or `d["name"]`.
FIELD_READ = re.compile(r"\bd\.([A-Za-z_][A-Za-z0-9_]*)")

# The page reads this one behind a guard and falls back to the weekday rule without it,
# so it is not part of the unconditional contract. It has its own tests in StaleAfter
# below, which require it to be published.
GUARDED_FIELDS = {"stale_after"}



def fields_the_page_reads() -> set[str]:
    html = PAGE.read_text()
    script = "\n".join(re.findall(r"<script>(.*?)</script>", html, re.S))
    found = set(FIELD_READ.findall(script))
    # `d` is also the name of a local in a few places; anything that is not a field of
    # the response object shows up as a missing key below, which is the signal we want.
    return found


class PageContract(unittest.TestCase):
    def setUp(self):
        self.html = PAGE.read_text()
        self.data = json.loads(PAGE_DATA.read_text())
        self.reads = fields_the_page_reads()

    def test_the_page_actually_reads_the_file(self):
        self.assertIn("data/nifty.json", self.html, "the page no longer fetches the data file")
        self.assertTrue(self.reads, "no field reads found in the page script")

    def test_every_field_the_page_reads_is_in_the_file(self):
        missing = sorted(self.reads - set(self.data) - GUARDED_FIELDS)
        self.assertEqual(missing, [], f"the page reads fields the file does not carry: {missing}")

    def test_the_file_has_nothing_the_page_would_silently_ignore(self):
        # Not fatal for a reader, but a field that nothing reads is usually a rename
        # that only half landed.
        unused = sorted(set(self.data) - self.reads)
        self.assertEqual(unused, [], f"fields in the file that the page never reads: {unused}")

    def test_the_ids_the_page_writes_into_exist_in_the_markup(self):
        ids_written = set(re.findall(r"getElementById\('([^']+)'\)", self.html))
        ids_present = set(re.findall(r'id="([^"]+)"', self.html))
        self.assertTrue(ids_written)
        self.assertEqual(sorted(ids_written - ids_present), [], "script writes into ids that are not in the page")

    def test_probability_fields_are_numbers(self):
        for key in ("p_fall1", "p_up", "normal_p_fall1", "normal_p_up"):
            self.assertIn(key, self.reads, f"the page should be reading {key}")
            self.assertIsInstance(self.data[key], (int, float), key)
            self.assertNotIsInstance(self.data[key], bool, key)

    def test_levels_are_the_five_rows_the_page_renders(self):
        self.assertIn("levels", self.reads)
        self.assertEqual(list(self.data["levels"].keys()), ["5", "25", "50", "75", "95"])

    def test_spot_and_vix_are_numbers(self):
        for key in ("spot", "vix"):
            self.assertIsInstance(self.data[key], (int, float), key)

    def test_alert_is_a_boolean_and_agrees_with_the_probability(self):
        self.assertIsInstance(self.data["alert"], bool)
        self.assertEqual(self.data["alert"], self.data["p_fall1"] > 0.25)

    def test_mode_is_one_of_the_two_runs(self):
        self.assertIn(self.data["mode"], ("morning", "evening"))

    def test_generated_at_is_a_timestamp_with_a_timezone(self):
        stamp = datetime.fromisoformat(self.data["generated_at"])
        self.assertIsNotNone(stamp.tzinfo, "generated_at should carry its timezone")

    def test_asof_close_date_is_a_date(self):
        date.fromisoformat(self.data["asof_close_date"])


    def test_the_generated_timestamp_is_not_older_than_the_close_it_describes(self):
        generated = datetime.fromisoformat(self.data["generated_at"]).date()
        asof = date.fromisoformat(self.data["asof_close_date"])
        self.assertGreaterEqual(generated, asof)


class StaleAfter(unittest.TestCase):
    """`stale_after` is the moment the run stops being current. The page trusts it, so it
    has to be there, carry a timezone, and agree with the close the run is for.

    Without it the page falls back to a weekday-only rule that cannot know about NSE
    holidays, and a forecast for a session that has already happened can be shown as if
    it were the next one.
    """

    def setUp(self):
        self.data = json.loads(PAGE_DATA.read_text())

    def cutoff(self):
        value = self.data.get("stale_after")
        if value is None:
            self.skipTest("stale_after is missing; test_stale_after_is_present reports it")
        return datetime.fromisoformat(value)

    def test_stale_after_is_present(self):
        self.assertIn(
            "stale_after",
            self.data,
            "web/data/nifty.json has no stale_after, so the page cannot tell that this run has expired",
        )

    def test_stale_after_is_a_timestamp_with_a_timezone(self):
        cutoff = self.cutoff()
        self.assertIsNotNone(cutoff.tzinfo, "stale_after should carry its timezone")

    def test_stale_after_comes_after_the_run_that_wrote_it(self):
        cutoff = self.cutoff()
        generated = datetime.fromisoformat(self.data["generated_at"])
        self.assertGreater(cutoff, generated)

    def test_stale_after_comes_after_the_close_it_describes(self):
        cutoff = self.cutoff()
        asof = date.fromisoformat(self.data["asof_close_date"])
        self.assertGreater(cutoff.date(), asof, "the run should still be current after the close it describes")

    def test_stale_after_is_the_next_session_not_a_week_away(self):
        # The next trading session is at most a few days out even across a long weekend
        # and a holiday, so a cutoff further away than that is a mistake, not a forecast.
        cutoff = self.cutoff()
        asof = date.fromisoformat(self.data["asof_close_date"])
        self.assertLessEqual((cutoff.date() - asof).days, 7, "stale_after is further out than the next session")


if __name__ == "__main__":
    unittest.main()
