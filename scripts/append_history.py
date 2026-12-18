#!/usr/bin/env python3
"""Append the published run to the run history the page's tabs read.

The page reads two files: ``web/data/nifty.json`` for the run it opens on, and
``web/data/history.json`` for every run behind a tab. This script is what keeps the
second one growing: it runs in the same commit that publishes a new live file, so the
run and its history entry always land together and nobody back-fills by hand.

The record is the same shape the model agent writes: the fields the tabs read, keyed
by ``run_id``, which is the IST date the run was generated on plus its mode, for
example ``2026-12-18-morning``. A run already in the file is left alone, so a
re-published file or a re-run of the workflow cannot duplicate or reorder anything.

Usage: append_history.py [live-file] [history-file]
Exit 0 when the history is current (appended, or already present), 1 when the live
file cannot be read or does not carry what a run record needs.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

LIVE = Path("web/data/nifty.json")
HISTORY = Path("web/data/history.json")
IST = timezone(timedelta(hours=5, minutes=30))
REQUIRED = (
    "generated_at",
    "mode",
    "asof_close_date",
    "spot",
    "vix",
    "p_fall1",
    "p_up",
    "levels",
    "alert",
)
LEVEL_KEYS = ("5", "25", "50", "75", "95")


def _stamp(live: dict) -> datetime:
    stamp = datetime.fromisoformat(live["generated_at"])
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=IST)
    return stamp.astimezone(IST)


def run_id_of(live: dict) -> str:
    """The model agent's id for a run: its IST date, then the mode."""
    return f"{_stamp(live).date().isoformat()}-{live['mode']}"


def record_of(live: dict) -> dict:
    """The run record as the history file stores it."""
    return {
        "run_id": run_id_of(live),
        "run_at_ist": _stamp(live).replace(tzinfo=None).isoformat(timespec="seconds"),
        "mode": live["mode"],
        "asof_close_date": live["asof_close_date"],
        "spot": live["spot"],
        "vix": live["vix"],
        "p_fall1": live["p_fall1"],
        "p_up": live["p_up"],
        "levels": {k: live["levels"][k] for k in LEVEL_KEYS},
        "alert": live["alert"],
    }


def main(argv: list[str]) -> int:
    live_path = Path(argv[1]) if len(argv) > 1 else LIVE
    history_path = Path(argv[2]) if len(argv) > 2 else HISTORY

    try:
        live = json.loads(live_path.read_text())
    except (OSError, ValueError) as e:
        print(f"cannot read {live_path}: {e}", file=sys.stderr)
        return 1

    missing = [k for k in REQUIRED if k not in live]
    if missing:
        print(f"{live_path} is missing {missing}", file=sys.stderr)
        return 1
    absent_levels = [k for k in LEVEL_KEYS if k not in (live["levels"] or {})]
    if absent_levels:
        print(f"{live_path} is missing levels {absent_levels}", file=sys.stderr)
        return 1

    try:
        history = json.loads(history_path.read_text()) if history_path.exists() else {"runs": []}
    except ValueError as e:
        print(f"cannot read {history_path}: {e}", file=sys.stderr)
        return 1
    runs = history.setdefault("runs", [])

    record = record_of(live)
    if any(r.get("run_id") == record["run_id"] for r in runs):
        print(f"{record['run_id']} is already in {history_path}")
        return 0

    runs.append(record)
    runs.sort(key=lambda r: str(r.get("run_at_ist", "")))
    history_path.write_text(json.dumps(history, indent=1, ensure_ascii=False) + "\n")
    print(f"appended {record['run_id']} to {history_path} ({len(runs)} runs)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
