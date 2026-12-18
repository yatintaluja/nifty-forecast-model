#!/usr/bin/env python3
"""Write one field of the run state, or the whole record.

Called by job.sh at each step, so the health signal can say which step failed without anyone reading
a log. Small enough to be obvious:

  python3 docker/state.py set --date 2026-12-18 --label daily --started <iso> --status running --step start
  python3 docker/state.py set --date 2026-12-18 --label daily --status ok --step done --detail "inputs=live"

The file is written whole and replaced in one step, so a reader never sees half a record.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))


def write(record):
    directory = Path(os.environ.get("STATE_DIR", "/state"))
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "last_run.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)
    with (directory / "history.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Record the state of a run.")
    ap.add_argument("command", choices=["set"], help="only 'set' for now")
    ap.add_argument("--date", required=True, help="the forecast date, YYYY-MM-DD")
    ap.add_argument("--label", default="daily", help="which scheduled run this is")
    ap.add_argument("--started", default="", help="when the job started, ISO")
    ap.add_argument("--status", required=True, choices=["running", "ok", "failed"])
    ap.add_argument("--step", default="", help="the step that ran or failed")
    ap.add_argument("--detail", default="", help="one line of detail for a human")
    args = ap.parse_args(argv)

    previous = {}
    path = Path(os.environ.get("STATE_DIR", "/state")) / "last_run.json"
    if path.exists() and args.status == "running":
        try:                                    # keep the previous success visible while a run goes
            previous = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            previous = {}

    record = {
        "date": args.date,
        "label": args.label,
        "status": args.status,
        "step": args.step,
        "detail": args.detail,
        "started_at": args.started or previous.get("started_at", ""),
        "updated_at": datetime.now(IST).isoformat(timespec="seconds"),
    }
    write(record)
    print(f"state: {record['status']} ({record['step']}) {record['detail']}".rstrip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
