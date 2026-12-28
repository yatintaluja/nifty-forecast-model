"""A dropped schedule has to announce itself, without crying wolf on a correct page.

The workflow files the "not publishing" issue when a run runs and fails. A run that never starts
files nothing, so before this check a dropped fire looked exactly like a quiet day: on 28 Dec 2026
the 08:35 fire never happened and the first sign was a reader noticing the date.

The check has to be right about the page it is judging. A note's identity is the session it is for
and the slot that wrote it, not when it was written: the pre-open note for Monday's session is
normally written the day before, and the first version of this check called that stale. These tests
pin both halves - the false alarm that must not fire, and the real gaps that must.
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


def note(session, slot, generated_at="2026-12-27T10:07:57+05:30"):
    return {"for_session": session, "slot": slot, "generated_at": generated_at}


class ExpectedSlot(unittest.TestCase):
    def test_before_the_morning_slot_the_page_answers_for_the_previous_close(self):
        # Monday 28 Dec 2026 06:45: the pre-open note is not due yet. 25 Dec is a holiday and the
        # 26th and 27th are the weekend, so the last slot is Thursday's close.
        self.assertEqual(note_freshness.expected_slot(at(28, 6, 45)), (dt.date(2026, 12, 24), "post-close"))

    def test_after_the_morning_slot_it_answers_for_this_morning(self):
        self.assertEqual(note_freshness.expected_slot(at(28, 9, 20)), (dt.date(2026, 12, 28), "pre-open"))

    def test_after_the_close_it_answers_for_this_evening(self):
        self.assertEqual(note_freshness.expected_slot(at(28, 17, 0)), (dt.date(2026, 12, 28), "post-close"))

    def test_a_weekend_answers_for_the_last_session_close(self):
        due = note_freshness.expected_slot(dt.datetime(2027, 1, 2, 10, 0, tzinfo=IST))
        self.assertEqual(due[1], "post-close")
        self.assertLess(due[0].weekday(), 5)


class Stale(unittest.TestCase):
    def test_a_pre_open_note_written_the_day_before_its_session_is_fresh(self):
        # The page on the morning of 28 Dec: the 28 Dec pre-open note, written on the 27th.
        bad, why = note_freshness.stale(note("2026-12-28", "pre-open"), at(28, 9, 20))
        self.assertFalse(bad, why)

    def test_that_same_note_is_fresh_before_the_morning_slot_too(self):
        bad, why = note_freshness.stale(note("2026-12-28", "pre-open"), at(28, 6, 45))
        self.assertFalse(bad, why)

    def test_the_previous_close_is_fresh_before_the_morning_slot(self):
        bad, why = note_freshness.stale(note("2026-12-24", "post-close"), at(28, 6, 45))
        self.assertFalse(bad, why)

    def test_a_note_from_before_the_last_slot_is_stale(self):
        bad, why = note_freshness.stale(note("2026-12-23", "post-close"), at(28, 6, 45))
        self.assertTrue(bad)
        self.assertIn("2026-12-24", why)

    def test_the_morning_note_is_stale_once_the_close_slot_has_passed(self):
        # What the page looks like at 16:30 if the evening note never lands.
        bad, why = note_freshness.stale(note("2026-12-28", "pre-open"), at(28, 16, 30))
        self.assertTrue(bad)
        self.assertIn("post-close slot for 2026-12-28", why)

    def test_the_evening_note_is_fresh_once_it_lands(self):
        bad, why = note_freshness.stale(note("2026-12-28", "post-close"), at(28, 16, 30))
        self.assertFalse(bad, why)

    def test_a_note_for_a_later_session_is_fresh(self):
        # a pre-open note for the next session, written after the open
        bad, why = note_freshness.stale(note("2026-12-29", "pre-open"), at(28, 11, 0))
        self.assertFalse(bad, why)

    def test_a_note_without_a_session_is_stale(self):
        bad, why = note_freshness.stale({"slot": "pre-open"}, at(28, 9, 20))
        self.assertTrue(bad)
        self.assertIn("no readable for_session", why)

    def test_a_note_with_an_unknown_slot_is_stale(self):
        bad, why = note_freshness.stale({"for_session": "2026-12-28", "slot": "midday"}, at(28, 9, 20))
        self.assertTrue(bad)
        self.assertIn("unknown slot", why)


if __name__ == "__main__":
    unittest.main()
