"""The published run appends itself to the run history, exactly once.

The page's tabs read web/data/history.json, and nothing in the daily publish writes
that file. scripts/append_history.py does, run by the append-history workflow on every
push that changes the live file. These tests pin the two things that would break the
tabs silently: a run that never lands, and a run that lands twice.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "append_history.py"

LIVE = {
    "generated_at": "2026-12-18T08:33:49+05:30",
    "mode": "morning",
    "asof_close_date": "2026-12-17",
    "spot": 25660.25,
    "vix": 14.16,
    "p_fall1": 0.03,
    "p_up": 0.772,
    "normal_p_fall1": 0.14,
    "normal_p_up": 0.53,
    "alert": False,
    "levels": {"5": 25335, "25": 25552, "50": 25672, "75": 25794, "95": 25972},
    "stale_after": "2026-12-18T17:00:00+05:30",
    "source": "daily.py morning",
}

OLDER = {
    "run_id": "2026-12-17-evening",
    "run_at_ist": "2026-12-17T16:41:21",
    "mode": "evening",
    "asof_close_date": "2026-12-17",
    "spot": 25660.25,
    "vix": 14.16,
    "p_fall1": 0.109,
    "p_up": 0.531,
    "levels": {"5": 25335, "25": 25552, "50": 25672, "75": 25794, "95": 25972},
    "alert": False,
}


class AppendRun(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="nifty-history-"))
        self.addCleanup(lambda: [p.unlink() for p in self.dir.iterdir()] and None)
        self.live = self.dir / "nifty.json"
        self.history = self.dir / "history.json"
        self.live.write_text(json.dumps(LIVE, indent=1) + "\n")
        self.history.write_text(json.dumps({"runs": [OLDER]}, indent=1) + "\n")

    def run_script(self):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.live), str(self.history)],
            capture_output=True,
            text=True,
            check=False,
        )

    def runs(self):
        return json.loads(self.history.read_text())["runs"]

    def test_the_published_run_is_appended_with_the_agents_id(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        runs = self.runs()
        self.assertEqual(len(runs), 2)
        new = runs[-1]
        self.assertEqual(new["run_id"], "2026-12-18-morning", "the run id should be the IST date plus the mode")
        self.assertEqual(new["run_at_ist"], "2026-12-18T08:33:49")
        self.assertEqual(new["mode"], "morning")
        self.assertEqual(new["asof_close_date"], "2026-12-17")
        self.assertEqual(new["p_fall1"], 0.03)
        self.assertEqual(new["p_up"], 0.772)
        self.assertEqual(list(new["levels"].keys()), ["5", "25", "50", "75", "95"])
        self.assertIs(new["alert"], False)
        self.assertNotIn("stale_after", new, "the record carries the fields the tabs read, nothing else")

    def test_the_older_runs_are_kept_and_stay_in_order(self):
        self.run_script()
        runs = self.runs()
        self.assertEqual(runs[0], OLDER, "an existing run must not be rewritten")
        self.assertLess(runs[0]["run_at_ist"], runs[-1]["run_at_ist"])

    def test_running_it_again_changes_nothing(self):
        self.run_script()
        first = self.history.read_bytes()
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.history.read_bytes(), first, "a second run must not duplicate or reformat the history")
        self.assertEqual(len(self.runs()), 2)

    def test_a_live_file_without_the_fields_a_run_needs_is_refused(self):
        broken = dict(LIVE)
        del broken["p_fall1"]
        self.live.write_text(json.dumps(broken, indent=1) + "\n")
        before = self.history.read_bytes()
        result = self.run_script()
        self.assertEqual(result.returncode, 1, "an incomplete live file should fail the workflow")
        self.assertIn("p_fall1", result.stderr)
        self.assertEqual(self.history.read_bytes(), before, "a refused run must not touch the history")

    def test_the_file_is_written_the_way_the_model_agent_writes_it(self):
        self.run_script()
        text = self.history.read_text()
        self.assertTrue(text.endswith("\n"))
        self.assertIn('\n "runs": [', text, "one-space indent, like the history the model agent produced")


if __name__ == "__main__":
    unittest.main()
