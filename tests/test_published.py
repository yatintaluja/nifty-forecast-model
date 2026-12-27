"""The workflow's "did this run's note actually land?" question, tested without git.

The failure this guards against: a re-run of a session whose branch was already merged once. The
branch gets a fresh note, the old pull request answers "merged", the workflow exits 0, and the note
stays on the branch while nothing is looking. The answer has to come from the note main carries,
not from a pull request.
"""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("published", ROOT / ".github" / "scripts" / "published.py")
published = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(published)


class IsPublished(unittest.TestCase):
    def test_the_same_run_on_main_counts(self):
        note = {"generated_at": "2026-12-27T09:57:55+05:30"}
        self.assertTrue(published.is_published(note, dict(note)))

    def test_a_newer_note_on_main_counts(self):
        ours = {"generated_at": "2026-12-27T09:57:55+05:30"}
        theirs = {"generated_at": "2026-12-27T16:20:01+05:30"}
        self.assertTrue(published.is_published(ours, theirs))

    def test_an_older_note_on_main_does_not(self):
        ours = {"generated_at": "2026-12-27T09:57:55+05:30"}
        theirs = {"generated_at": "2026-12-27T09:51:59+05:30"}
        self.assertFalse(published.is_published(ours, theirs))

    def test_nothing_readable_on_main_does_not(self):
        self.assertFalse(published.is_published({"generated_at": "2026-12-27T09:57:55+05:30"}, None))

    def test_an_undated_note_on_either_side_does_not(self):
        self.assertFalse(published.is_published({"generated_at": ""}, {"generated_at": "2026-12-27T09:57:55+05:30"}))
        self.assertFalse(published.is_published({"generated_at": "2026-12-27T09:57:55+05:30"}, {"generated_at": ""}))


if __name__ == "__main__":
    unittest.main()
