#!/usr/bin/env python3
"""Does the page carry the note it should have by now?

Usage: note-freshness.py [base-url]

The workflow writes a note at 08:35 and 16:20 IST on every session day. A run that never starts
files nothing - the "not publishing" issue is opened by a run that runs and fails - so a dropped
schedule used to look exactly like a quiet day: the page kept the note it had, nothing was said,
and the first anyone knew was a reader noticing the date. That is how 28 Dec 2026 lost its Monday
refresh.

The question is which note the page carries, not when it was written. A note's identity is the
session it is for and the slot that wrote it, so a pre-open note written on Sunday evening is the
right note for Monday's open and must not be called stale for being a day old - the first version
of this check compared generated_at against the slot time and cried wolf on exactly that. What
matters is whether the page's (for_session, slot) is at least as late as the most recent slot that
has already passed: the same session's post-close beats its pre-open, and any later session beats
both.

Exit 0 when the page carries the note that is due or a later one, 1 when it carries an earlier
one or nothing readable, 2 when there is no session day to measure against.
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
SLOTS = ((16, 20, "post-close"), (8, 35, "pre-open"))


def expected_slot(now: dt.datetime) -> tuple[dt.date, str] | None:
    """The session and slot of the most recent write that has already passed."""
    day = now.date()
    for _ in range(10):
        if analysis.is_session(day):
            for hour, minute, slot in SLOTS:
                at = dt.datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST)
                if at <= now:
                    return day, slot
        day -= dt.timedelta(days=1)
    return None


def order(key: tuple[dt.date, str]) -> tuple[int, int]:
    """A note for a later session is later; for one session, the close beats the open."""
    session, slot = key
    return session.toordinal(), 1 if slot == "post-close" else 0


def stale(note: dict, now: dt.datetime) -> tuple[bool, str]:
    """Whether the page carries an earlier note than the slot that has passed, and why."""
    want = expected_slot(now)
    if want is None:
        return False, "no session day in the last ten, so no note is due"
    try:
        session = dt.date.fromisoformat(str(note.get("for_session")))
    except ValueError:
        return True, f"the page carries no readable for_session (got {note.get('for_session')!r})"
    slot = str(note.get("slot") or "")
    if slot not in ("pre-open", "post-close"):
        return True, f"the page carries an unknown slot {slot!r}"
    carried = f"the {slot} note for {session.isoformat()}"
    due = f"the {want[1]} slot for {want[0].isoformat()}"
    if order((session, slot)) < order(want):
        return True, f"the page carries {carried}, but {due} has passed"
    return False, f"the page carries {carried}; the latest slot due was {due}"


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
