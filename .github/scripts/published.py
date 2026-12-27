#!/usr/bin/env python3
"""Has main got the note this run wrote?

Usage: published.py [--ref origin/main] [--note web/data/analysis.json]

Exit 0 when the note main carries is at least as new as the one in the working tree, 1 when it is
older or missing, 2 when the question cannot be answered at all.

Why not ask git whether this commit is in main: the publish is a squash merge, which writes a new
commit, so the branch's SHA never appears in main however cleanly the merge went. Why not ask
whether the branch has a merged pull request: a re-run of a session whose branch was merged once
already finds that old pull request and answers yes before this run has published anything, so the
workflow exits 0 with the note still sitting on the branch. That is a silent failure, and a silent
failure is the one kind nothing is watching for.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def is_published(ours: dict, theirs: dict | None) -> bool:
    """True when the note main carries is at least as new as the one in the working tree."""
    if not theirs:
        return False
    ours_at = str(ours.get("generated_at") or "")
    theirs_at = str(theirs.get("generated_at") or "")
    return bool(ours_at and theirs_at and theirs_at >= ours_at)


def on_main(ref: str, path: str) -> dict | None:
    """The note as main commits it, or None when git cannot answer."""
    try:
        out = subprocess.run(["git", "show", f"{ref}:{path}"], capture_output=True, check=True, timeout=60)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        return None
    try:
        return json.loads(out.stdout)
    except ValueError:
        return None


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default="origin/main")
    ap.add_argument("--note", default="web/data/analysis.json")
    args = ap.parse_args(argv[1:])

    try:
        ours = json.loads(Path(args.note).read_text())
    except (OSError, ValueError) as exc:
        print(f"cannot read {args.note}: {exc}", file=sys.stderr)
        return 2
    theirs = on_main(args.ref, args.note)
    if is_published(ours, theirs):
        print(f"published: {args.ref} carries {theirs.get('run_id')} generated "
              f"{theirs.get('generated_at')}; this run is {ours.get('generated_at')}")
        return 0
    carried = theirs or {}
    print(f"not published: {args.ref} carries {carried.get('run_id', 'nothing')} generated "
          f"{carried.get('generated_at', 'nothing')}; this run is {ours.get('generated_at')}",
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
