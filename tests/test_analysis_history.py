"""The note's history entry is a snapshot of a slot, not a line in a log.

A run_id is the IST date plus the slot, so the same slot is written more than once whenever a
push to main re-runs it. The tab has to show the note the live page shows. A record that kept the
first write and took the newest judgement paired one note's text with another note's reading: on
27 Dec 2026 the tab carried three April 2024 headlines under a judgement written for a note that
had none.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "append_analysis.py"


def note(generated_at, news=2, judgement=None):
    return {"run_id": "2026-12-27-pre-open", "generated_at": generated_at, "slot": "pre-open",
            "for_session": "2026-12-28", "headline": "Nifty 25,280.40 into the 28 Dec session",
            "news": [{"title": f"headline {i}"} for i in range(news)], "judgement": judgement}


class AppendNote(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.live = self.dir / "analysis.json"
        self.history = self.dir / "analysis_history.json"

    def write_live(self, record):
        self.live.write_text(json.dumps(record, indent=1) + "\n")

    def run_script(self):
        return subprocess.run([sys.executable, str(SCRIPT), str(self.live), str(self.history)],
                              capture_output=True, text=True, check=False)

    def runs(self):
        return json.loads(self.history.read_text())["runs"]

    def test_a_slot_not_in_the_history_is_appended(self):
        self.write_live(note("2026-12-27T09:51:59+05:30"))
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.runs()), 1)

    def test_a_newer_write_of_the_same_slot_replaces_the_record(self):
        self.write_live(note("2026-12-27T09:51:59+05:30", news=12))
        self.run_script()
        self.write_live(note("2026-12-27T10:07:57+05:30", news=9))
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        runs = self.runs()
        self.assertEqual(len(runs), 1, "one slot stays one record")
        self.assertEqual(runs[0]["generated_at"], "2026-12-27T10:07:57+05:30")
        self.assertEqual(len(runs[0]["news"]), 9, "the record is the note that is live")

    def test_an_older_write_of_the_same_slot_is_left_alone(self):
        self.write_live(note("2026-12-27T10:07:57+05:30"))
        self.run_script()
        before = self.history.read_bytes()
        self.write_live(note("2026-12-27T09:51:59+05:30", news=12))
        self.assertEqual(self.run_script().returncode, 0)
        self.assertEqual(self.history.read_bytes(), before,
                         "an older write must not overwrite a newer record")

    def test_replacing_a_record_keeps_the_other_runs(self):
        other = {"run_id": "2026-12-24-post-close", "generated_at": "2026-12-24T16:20:00+05:30"}
        self.history.write_text(json.dumps({"runs": [other, note("2026-12-27T09:51:59+05:30")]}, indent=1) + "\n")
        self.write_live(note("2026-12-27T10:07:57+05:30"))
        self.assertEqual(self.run_script().returncode, 0)
        runs = self.runs()
        self.assertEqual([r["run_id"] for r in runs], ["2026-12-24-post-close", "2026-12-27-pre-open"])
        self.assertEqual(runs[1]["generated_at"], "2026-12-27T10:07:57+05:30")


if __name__ == "__main__":
    unittest.main()
