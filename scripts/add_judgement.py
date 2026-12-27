#!/usr/bin/env python3
"""Put Instinct's judgement into a note the workflow already wrote.

The note's numbers, tables, scenarios and headlines are generated; the judgement is not. This
script is the only way that judgement gets into the file, and it is deliberately narrow:

* It edits one field. It cannot touch the model, the probabilities, the levels, the prices or the
  headlines, and it cannot add a section.
* It refuses a figure the note does not already carry. The judgement is allowed to refer to a
  number that is on the page and not to produce one, which is the difference between reading a
  table and inventing one.
* It is labelled on the page as judgment, with the time it was written.
* It keeps the history entry for the same run in step, so the tab and the live page agree: it
  stamps the entry that is the note it judged, and an older write of the same slot is replaced by
  that note rather than stamped with a judgement written against a different one.

Usage:
  python3 scripts/add_judgement.py --text-file /tmp/judgement.txt
  python3 scripts/add_judgement.py --text-file /tmp/judgement.txt --note web/data/analysis.json
  python3 scripts/add_judgement.py --clear

Exit 0 when the judgement is in the file, 1 when it is refused (with the reason).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
LIVE = Path("web/data/analysis.json")
HISTORY = Path("web/data/analysis_history.json")
MIN_CHARS, MAX_CHARS = 120, 900
MAX_SENTENCES = 6

# Words that would claim a measurement the judgement did not make.
FORBIDDEN = ("the model says", "our model", "we measured", "the data proves", "guaranteed",
             "will definitely", "sure thing")


def sentences_of(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", " ".join(text.split())) if p.strip()]
    return parts


def numbers_in(text: str) -> set[str]:
    """Numeric tokens, normalised so 25,280.40 and 25280.4 compare equal."""
    found = set()
    for token in re.findall(r"\d[\d,]*(?:\.\d+)?", text):
        cleaned = token.replace(",", "").rstrip(".")
        found.add(cleaned)
        if cleaned.endswith(".0"):
            found.add(cleaned[:-2])
    return found


def check(text: str, record: dict) -> list[str]:
    problems = []
    stripped = text.strip()
    if not stripped:
        return ["the judgement is empty"]
    if len(stripped) < MIN_CHARS:
        problems.append(f"too short at {len(stripped)} characters; a judgement worth reading is "
                        f"at least {MIN_CHARS}")
    if len(stripped) > MAX_CHARS:
        problems.append(f"too long at {len(stripped)} characters; {MAX_CHARS} is the ceiling, "
                        f"because the note is read before the open")
    sentences = sentences_of(stripped)
    if len(sentences) > MAX_SENTENCES:
        problems.append(f"{len(sentences)} sentences; {MAX_SENTENCES} is the ceiling")
    low = stripped.lower()
    for phrase in FORBIDDEN:
        if phrase in low:
            problems.append(f"claims more than it can: {phrase!r}")
    known = numbers_in(json.dumps(record, ensure_ascii=False))
    invented = sorted(n for n in numbers_in(stripped) if n not in known)
    if invented:
        problems.append("carries figures the note does not already show: "
                        + ", ".join(invented[:6]))
    return problems


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--text-file", help="a file holding the judgement, 2 to 6 sentences")
    ap.add_argument("--note", default=str(LIVE))
    ap.add_argument("--history", default=str(HISTORY))
    ap.add_argument("--at", help="ISO timestamp; defaults to now in IST")
    ap.add_argument("--clear", action="store_true", help="remove the judgement from the note")
    ap.add_argument("--replace", action="store_true", help="overwrite one that is already there")
    args = ap.parse_args(argv[1:])

    note_path = Path(args.note)
    try:
        record = json.loads(note_path.read_text())
    except (OSError, ValueError) as e:
        print(f"cannot read {note_path}: {e}", file=sys.stderr)
        return 1
    if not record.get("run_id"):
        print(f"{note_path} carries no run_id", file=sys.stderr)
        return 1

    if args.clear:
        record["judgement"] = None
    else:
        if record.get("judgement") and not args.replace:
            print(f"{record['run_id']} already carries a judgement; pass --replace to rewrite it",
                  file=sys.stderr)
            return 1
        if not args.text_file:
            print("--text-file is required", file=sys.stderr)
            return 1
        text = Path(args.text_file).read_text().strip()
        problems = check(text, record)
        if problems:
            for problem in problems:
                print(f"  REFUSED {problem}", file=sys.stderr)
            return 1
        stamp = args.at or datetime.now(IST).replace(microsecond=0).isoformat()
        record["judgement"] = {
            "sentences": sentences_of(text),
            "at": stamp,
            "by": "Instinct",
            "basis": "judgement written on top of the measured note; every figure in it is one "
                     "the note already shows",
        }

    note_path.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")

    history_path = Path(args.history)
    if history_path.exists():
        try:
            history = json.loads(history_path.read_text())
        except ValueError:
            history = None
        if isinstance(history, dict) and isinstance(history.get("runs"), list):
            for index, run in enumerate(history["runs"]):
                if run.get("run_id") != record["run_id"]:
                    continue
                if str(run.get("generated_at", "")) == str(record.get("generated_at", "")):
                    run["judgement"] = record["judgement"]
                else:
                    # The tab holds a different write of this slot. Stamping this judgement onto it
                    # would pair one note's text with another note's reading, which is how the 27 Dec
                    # tab came to show April 2024 headlines under a judgement written at 10:08. The
                    # record the tab shows has to be the note that was judged.
                    history["runs"][index] = record
            history_path.write_text(json.dumps(history, indent=1, ensure_ascii=False) + "\n")

    if record["judgement"]:
        print(f"{record['run_id']}: judgement added, {len(record['judgement']['sentences'])} "
              f"sentences, {len(' '.join(record['judgement']['sentences']))} characters")
    else:
        print(f"{record['run_id']}: judgement cleared")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
