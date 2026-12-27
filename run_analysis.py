#!/usr/bin/env python3
"""One command for the market note: build it, check it, put it on the page.

  1. build    analysis.py <slot> fetches the prices and the headlines and writes the record
  2. check    the checks below, which are about the page's integrity rather than the market
  3. publish  web/data/analysis.json, the file the page opens on
  4. history  scripts/append_analysis.py adds the record to web/data/analysis_history.json
  5. tests    the offline unit tests
  6. summary  what was published, and the git command that would push it

It does not push: `.github/workflows/analysis.yml` does that, so a run on a server and a run
here behave the same way up to the commit.

Usage:
  python3 run_analysis.py pre-open
  python3 run_analysis.py post-close
  python3 run_analysis.py            # the slot the clock is in
  python3 run_analysis.py post-close --no-publish   # build and check, leave web/data alone
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIVE = HERE / "web" / "data" / "analysis.json"
MODEL = HERE / "web" / "data" / "nifty.json"
HISTORY = HERE / "web" / "data" / "analysis_history.json"
RUNS = HERE / "runs"

REQUIRED = ("run_id", "generated_at", "slot", "for_session", "asof_close_date", "spot",
            "headline", "stance", "sections", "signals", "news", "data_health", "sources",
            "method", "scenarios")


def run(cmd, echo=False):
    print("$ " + " ".join(str(c) for c in cmd))
    proc = subprocess.run([str(c) for c in cmd], cwd=HERE, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout + proc.stderr)
        raise SystemExit(f"run_analysis: {cmd[1] if len(cmd) > 1 else cmd[0]} failed "
                         f"(exit {proc.returncode}); nothing was published")
    if echo and proc.stdout.strip():
        print("  " + proc.stdout.strip().replace("\n", "\n  "))
    return proc.stdout


def check_analysis(record, model_path=None):
    """What has to be true before this record goes on a page a person reads.

    `model_path` is for the tests: the container runs the model before it runs these tests, so
    the committed file is not the run the note was built from. A real run always compares against
    the live file.
    """
    problems = []
    for key in REQUIRED:
        if key not in record:
            problems.append(f"missing {key}")
    if problems:
        return problems

    try:
        stamp = datetime.fromisoformat(record["generated_at"])
        if stamp.tzinfo is None:
            problems.append("generated_at has no timezone")
        datetime.fromisoformat(record["for_session"])
        datetime.fromisoformat(record["asof_close_date"])
    except (TypeError, ValueError) as e:
        problems.append(f"a timestamp does not parse: {e}")

    if record["slot"] not in ("pre-open", "post-close"):
        problems.append(f"slot is {record['slot']!r}")
    if not 5000 < record["spot"] < 60000:
        problems.append(f"spot {record['spot']} is outside 5000..60000")

    stance = record["stance"]
    if stance.get("direction") not in ("up", "down", "two-way"):
        problems.append(f"stance direction is {stance.get('direction')!r}")
    if stance.get("confidence") not in ("low", "moderate"):
        problems.append(f"stance confidence is {stance.get('confidence')!r}")
    if not (stance.get("text") or "").strip():
        problems.append("the stance has no text")

    sections = record["sections"]
    if len(sections) < 5:
        problems.append(f"only {len(sections)} sections")
    for i, section in enumerate(sections, start=1):
        if section.get("n") != i:
            problems.append(f"section {i} is numbered {section.get('n')}")
        if not (section.get("title") or "").strip():
            problems.append(f"section {i} has no title")
        if not (section.get("label") or "").strip():
            problems.append(f"section {i} does not say whether it is fact or judgment")
        if not section.get("paragraphs") and not section.get("news"):
            problems.append(f"section {i} has nothing in it")

    signals = record["signals"]
    if len(signals) < 3:
        problems.append(f"only {len(signals)} signals")
    for s in signals:
        if s.get("direction") not in (-1, 0, 1):
            problems.append(f"signal {s.get('key')} has direction {s.get('direction')!r}")
        for field in ("name", "reading", "channel", "impact"):
            if not (s.get(field) or "").strip():
                problems.append(f"signal {s.get('key')} has no {field}")

    for item in record["news"]:
        if not str(item.get("url", "")).startswith("http"):
            problems.append(f"headline without a link: {item.get('name')!r}")
        if not (item.get("title") or "").strip():
            problems.append("a headline has no title")

    if len(record["scenarios"]) != 3:
        problems.append(f"{len(record['scenarios'])} scenarios, expected 3")

    health = record["data_health"]
    if health.get("status") not in ("ok", "late", "partial"):
        problems.append(f"data_health is {health.get('status')!r}")
    if health.get("status") != "ok" and not (health.get("note") or "").strip():
        problems.append("the data is not clean but the note does not say why")

    # The note quotes the model. It must quote the published one, not a copy that has drifted.
    model = record.get("model")
    model_file = Path(model_path) if model_path else MODEL
    if model and model_file.exists():
        try:
            live = json.loads(model_file.read_text())
        except ValueError:
            live = None
        if live:
            if round(model["p_fall1"], 4) != round(live["p_fall1"], 4):
                problems.append(f"the note quotes P(fall) {model['p_fall1']} but the page publishes "
                                f"{live['p_fall1']}")
            if model["levels"] != live["levels"]:
                problems.append("the note quotes levels that differ from the published run")
    return problems


def main(argv):
    ap = argparse.ArgumentParser()
    # "auto" is what the workflow passes when it does not choose: the clock decides the slot.
    ap.add_argument("slot", nargs="?", default=None, choices=[None, "auto", "pre-open", "post-close"])
    ap.add_argument("--no-publish", action="store_true")
    ap.add_argument("--no-tests", action="store_true")
    args = ap.parse_args(argv[1:])

    slot = None if args.slot in (None, "auto") else args.slot
    cmd = [sys.executable, "analysis.py"] + ([slot] if slot else [])
    run(cmd, echo=True)

    built = sorted(RUNS.glob("*-analysis.json"), key=lambda p: p.stat().st_mtime)
    if not built:
        raise SystemExit("run_analysis: analysis.py wrote no record")
    record = json.loads(built[-1].read_text())

    problems = check_analysis(record)
    if problems:
        for p in problems:
            print(f"  FAIL {p}", file=sys.stderr)
        raise SystemExit("run_analysis: the record did not pass its checks; nothing was published")

    if args.no_publish:
        print("  PASS checks; web/data left alone (--no-publish)")
    else:
        LIVE.parent.mkdir(parents=True, exist_ok=True)
        LIVE.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
        print(f"  wrote {LIVE.relative_to(HERE)}: {record['slot']} for {record['for_session']}, "
              f"data {record['data_health']['status']}")
        run([sys.executable, "scripts/append_analysis.py"], echo=True)

    if not args.no_tests:
        run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_analysis*.py"])

    print("summary:")
    print(f"  slot        {record['slot']} for the {record['for_session']} session")
    print(f"  as of       the {record['asof_close_date']} close, Nifty {record['spot']:,.2f}")
    print(f"  stance      {record['stance']['direction']} ({record['stance']['confidence']})")
    print(f"  data        {record['data_health']['status']}")
    print(f"  headline    {record['headline']}")
    if not args.no_publish:
        print("  publish     git add web/data/analysis.json web/data/analysis_history.json "
              "&& git commit -m '<slot> market note for <date>'")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
