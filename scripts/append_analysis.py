#!/usr/bin/env python3
"""Add the published note to the history the page's tabs read.

The page reads ``web/data/analysis.json`` for the note it opens on and
``web/data/analysis_history.json`` for the ones behind its tabs. This script keeps the second
file growing in the same commit that publishes the first, so a note and its history entry
always land together.

Records are keyed on ``run_id`` (the IST date plus the slot, e.g. ``2026-12-28-pre-open``). A
run_id names a slot, not a write: a push to main re-runs the slot, and a retry can succeed where
a first attempt half-finished. The record for a slot is therefore the newest write of it - the one
the live file carries - and a write is left alone only when the record already in the file is at
least as new. The earlier rule kept the first write of a slot, which left the page's tab showing a
note the page no longer had. The file keeps the most recent KEEP notes: it is fetched in full by
the page, so it is a window rather than an archive.

Usage: append_analysis.py [live-file] [history-file]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

LIVE = Path("web/data/analysis.json")
HISTORY = Path("web/data/analysis_history.json")
KEEP = 24


def main(argv: list[str]) -> int:
    live_path = Path(argv[1]) if len(argv) > 1 else LIVE
    history_path = Path(argv[2]) if len(argv) > 2 else HISTORY

    try:
        live = json.loads(live_path.read_text())
    except (OSError, ValueError) as e:
        print(f"cannot read {live_path}: {e}", file=sys.stderr)
        return 1
    if not live.get("run_id") or not live.get("generated_at"):
        print(f"{live_path} carries no run_id or generated_at", file=sys.stderr)
        return 1

    try:
        history = json.loads(history_path.read_text()) if history_path.exists() else {"runs": []}
    except ValueError as e:
        print(f"cannot read {history_path}: {e}", file=sys.stderr)
        return 1
    runs = history.setdefault("runs", [])

    existing = next((i for i, r in enumerate(runs) if r.get("run_id") == live["run_id"]), None)
    if existing is not None and str(runs[existing].get("generated_at", "")) >= str(live["generated_at"]):
        print(f"{live['run_id']} is already in {history_path} at "
              f"{runs[existing].get('generated_at')}; this write is {live['generated_at']}, so it is "
              f"left alone")
        return 0
    if existing is not None:
        runs[existing] = live
        verb = "replaced"
    else:
        runs.append(live)
        verb = "appended"
    runs.sort(key=lambda r: str(r.get("generated_at", "")))
    del runs[:-KEEP]
    history_path.write_text(json.dumps(history, indent=1, ensure_ascii=False) + "\n")
    print(f"{verb} {live['run_id']} at {live['generated_at']} in {history_path} "
          f"({len(runs)} notes kept)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
