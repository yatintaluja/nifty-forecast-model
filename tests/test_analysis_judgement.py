"""The judgement block is the one part of the note a person writes, so the guard on it is the
point: it can add a reading of the numbers and nothing else. These tests hold that line."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import add_judgement  # noqa: E402

NOTE = {
    "run_id": "2026-12-28-pre-open", "generated_at": "2026-12-28T08:35:00+05:30",
    "slot": "pre-open", "for_session": "2026-12-28", "asof_close_date": "2026-12-24",
    "spot": 25280.4, "headline": "Nifty 25,280.40 into the 28 Dec session",
    "judgement": None,
    "stance": {"direction": "up", "confidence": "low", "score": 1.2,
               "short": "Leans up for this session, low confidence.",
               "text": "Read as a rule over the measured moves above, the odds point up."},
    "sections": [{"n": 1, "title": "Where the market stands", "label": "Facts",
                  "paragraphs": ["The Nifty closed at 25,280.40 on 24 Dec 2026."]}],
}

GOOD = ("The tape is pointing up for reasons that have little to do with India: a softer dollar "
        "and a firm American close, while the index itself has lost ground over the week. That "
        "combination usually produces a gap at the open that fades once domestic sellers arrive, "
        "so I would treat a strong start as noise unless the banks lead it. The one thing that "
        "would change my mind is the rupee steadying alongside the dollar, which would suggest "
        "foreign money is not leaving.")


class Judgement(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.note = Path(self.tmp.name) / "analysis.json"
        self.note.write_text(json.dumps(NOTE))
        self.history = Path(self.tmp.name) / "history.json"
        self.history.write_text(json.dumps({"runs": [dict(NOTE)]}))
        self.text = Path(self.tmp.name) / "j.txt"

    def run_with(self, text):
        self.text.write_text(text)
        return add_judgement.main(["add_judgement.py", "--text-file", str(self.text),
                                   "--note", str(self.note), "--history", str(self.history)])

    def test_a_reading_of_the_numbers_is_accepted(self):
        self.assertEqual(self.run_with(GOOD), 0)
        record = json.loads(self.note.read_text())
        self.assertTrue(record["judgement"]["sentences"])
        self.assertEqual(record["judgement"]["by"], "Instinct")
        self.assertIn("at", record["judgement"])
        history = json.loads(self.history.read_text())
        self.assertEqual(history["runs"][0]["judgement"], record["judgement"])

    def test_an_older_write_of_the_slot_is_replaced_by_the_note_that_was_judged(self):
        stale = dict(NOTE)
        stale["generated_at"] = "2026-12-27T09:51:59+05:30"
        self.history.write_text(json.dumps({"runs": [stale]}))
        self.assertEqual(self.run_with(GOOD), 0)
        entry = json.loads(self.history.read_text())["runs"][0]
        self.assertEqual(entry["generated_at"], NOTE["generated_at"],
                         "the tab must show the note the judgement was written against")
        self.assertEqual(entry["judgement"]["sentences"],
                         json.loads(self.note.read_text())["judgement"]["sentences"])

    def test_a_figure_the_note_does_not_carry_is_refused(self):
        self.assertEqual(self.run_with(GOOD + " I expect 26,400 by Friday."), 1)
        self.assertIsNone(json.loads(self.note.read_text())["judgement"])

    def test_a_figure_the_note_does_carry_is_allowed(self):
        self.assertEqual(self.run_with(GOOD + " The 25,280.40 close is the level to watch."), 0)

    def test_padding_is_refused(self):
        self.assertEqual(self.run_with("Looks fine to me."), 1)

    def test_a_wall_of_text_is_refused(self):
        self.assertEqual(self.run_with(GOOD * 4), 1)

    def test_a_claim_of_certainty_is_refused(self):
        self.assertEqual(self.run_with(GOOD + " This is a guaranteed outcome."), 1)

    def test_it_will_not_quietly_overwrite_itself(self):
        self.assertEqual(self.run_with(GOOD), 0)
        self.assertEqual(self.run_with(GOOD), 1)

    def test_it_can_be_cleared(self):
        self.assertEqual(self.run_with(GOOD), 0)
        self.assertEqual(add_judgement.main(["add_judgement.py", "--clear",
                                             "--note", str(self.note),
                                             "--history", str(self.history)]), 0)
        self.assertIsNone(json.loads(self.note.read_text())["judgement"])

    def test_the_note_ships_with_the_field_so_the_page_never_guesses(self):
        self.assertIn("judgement", NOTE)
        page = (ROOT / "web" / "analysis" / "index.html").read_text()
        self.assertIn("record.judgement", page)


if __name__ == "__main__":
    unittest.main()
