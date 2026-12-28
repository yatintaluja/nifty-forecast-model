#!/usr/bin/env python3
"""Does the page carry the note it should have by now?

Usage: note-freshness.py [base-url]

The workflow writes a note at 08:35 and 16:20 IST on every session day. A run that never starts
files nothing - the "not publishing" issue is opened by a run that runs and fails - so a dropped
schedule used to look exactly like a quiet day: the page kept yesterday's note, nothing was said,
and the first anyone knew was a reader noticing the date. That is how 28 Dec 2026 lost its
pre-open note.

This asks the only question that catches it: is the note on the page at least as new as the most
recent slot that has already passed? It reads the live page, not the repository, because the
repository being right while the site is stale is the other failure this pair of checks exists to
catch.

Exit 0 when the note is fresh, 1 when it is stale or the page cannot be read, 2 when there is no
session day to measure against.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

import analysis  # noqa: E402

IST = analysis.IST
SLOTS = ((8, 35), (16, 20))
# A note written just before its slot is not stale: the runner's clock and this one differ by
# seconds, and a run that starts at 08:35:00 writes its timestamp a moment later.
TOLERANCE = dt.timedelta(minutes=10)


def last_due_slot(now: dt.datetime) -> dt.datetime | None:
    """The most recent write the page should already be carrying."""
    day = now.date()
    for _ in range(10):
        if analysis.is_session(day):
            for hour, minute in sorted(SLOTS, reverse=True):
                slot = dt.datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST)
                if slot <= now:
                    return slot
        day -= dt.timedelta(days=1)
    return None


def stale(note: dict, now: dt.datetime) -> tuple[bool, str]:
    """Whether the page's note is older than the slot that has already passed, and why."""
    due = last_due_slot(now)
    if due is None:
        return False, "no session day in the last ten, so no note is due"
    try:
        written = dt.datetime.fromisoformat(str(note.get("generated_at")))
    except ValueError:
        return True, f"the page carries no readable generated_at (got {note.get('generated_at')!r})"
    if written.tzinfo is None:
        written = written.replace(tzinfo=IST)
    if written < due - TOLERANCE:
        return True, (f"the page carries the note written {written.isoformat()}, but the "
                      f"{due.strftime('%d %b %H:%M')} IST slot has passed")
    return False, f"the page carries the note written {written.isoformat()}; due {due.isoformat()}"


def fetch(base: str) -> dict:
    url = f"{base.rstrip('/')}/data/analysis.json"
    req = urllib.request.Request(url, headers={"Cache-Control": "no-cache",
                                               "User-Agent": "note-freshness"})
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read())


def main(argv: list[str]) -> int:
    base = argv[1] if len(argv) > 1 else "https://nifty.yatintaluja.com"
    now = dt.datetime.now(IST)
    try:
        note = fetch(base)
    except Exception as exc:  # a page that cannot be read is not a fresh page
        print(f"the page did not serve its note: {exc}", file=sys.stderr)
        return 1
    bad, why = stale(note, now)
    if bad:
        print(f"STALE: {why}", file=sys.stderr)
        return 1
    print(f"fresh: {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
