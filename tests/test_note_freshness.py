"""A dropped schedule has to announce itself.

The workflow files the "not publishing" issue when a run runs and fails. A run that never starts
files nothing, so before this check a dropped fire looked exactly like a quiet day: on 28 Dec 2026
the 08:35 fire never happened, the page kept the previous note, and the first sign was a reader
noticing the date. These tests pin the two decisions that make the check useful rather than noisy:
which slot the page is measured against, and when a note written just before its slot counts as
fresh.
"""
import datetime as dt
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SPEC = importlib.util.spec_from_file_location("note_freshness", ROOT / ".github" / "scripts" / "note-freshness.py")
note_freshness = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(note_freshness)

IST = note_freshness.IST


def at(day, hour, minute=0):
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=IST)


def note(generated_at):
    return {"generated_at": generated_at}


class LastDueSlot(unittest.TestCase):
    def test_before_the_morning_slot_the_page_answers_for_the_previous_close(self):
        # Monday 28 Dec 2026, 06:45: the pre-open note is not due yet, Thursday's close is.
        self.assertEqual(note_freshness.last_due_slot(at(28, 6, 45)), dt.datetime(2026, 12, 24, 16, 20, tzinfo=IST))

    def test_after_the_morning_slot_it_answers_for_this_morning(self):
        self.assertEqual(note_freshness.last_due_slot(at(28, 9, 20)), dt.datetime(2026, 12, 28, 8, 35, tzinfo=IST))

    def test_after_the_close_it_answers_for_this_evening(self):
        self.assertEqual(note_freshness.last_due_slot(at(28, 17, 0)), dt.datetime(2026, 12, 28, 16, 20, tzinfo=IST))

    def test_a_weekend_answers_for_fridays_close(self):
        # Saturday 2 Jan 2027 is not a session; the last slot is Friday 1 Jan only if it traded.
        due = note_freshness.last_due_slot(dt.datetime(2027, 1, 2, 10, 0, tzinfo=IST))
        self.assertEqual(due.weekday() < 5, True)
        self.assertEqual((due.hour, due.minute), (16, 20))


class Stale(unittest.TestCase):
    def test_the_notes_from_the_previous_close_are_fresh_before_the_morning_slot(self):
        bad, _ = note_freshness.stale(note("2026-12-27T10:07:57+05:30"), at(28, 6, 45))
        self.assertFalse(bad)

    def test_a_note_from_before_the_last_slot_is_stale(self):
        bad, why = note_freshness.stale(note("2026-12-23T16:21:00+05:30"), at(28, 6, 45))
        self.assertTrue(bad)
        self.assertIn("24 Dec 16:20", why)

    def test_a_note_written_just_before_its_slot_is_not_stale(self):
        # the runner's clock and this one differ by seconds
        bad, _ = note_freshness.stale(note("2026-12-28T08:30:00+05:30"), at(28, 9, 20))
        self.assertFalse(bad)

    def test_a_note_without_a_date_is_stale(self):
        bad, why = note_freshness.stale({"generated_at": None}, at(28, 9, 20))
        self.assertTrue(bad)
        self.assertIn("no readable generated_at", why)

    def test_the_missing_pre_open_note_of_28_december_would_have_been_caught(self):
        # What the page actually carried at 09:20 that morning: the previous day's note.
        bad, why = note_freshness.stale(note("2026-12-27T10:07:57+05:30"), at(28, 9, 20))
        self.assertTrue(bad)
        self.assertIn("28 Dec 08:35", why)


if __name__ == "__main__":
    unittest.main()
