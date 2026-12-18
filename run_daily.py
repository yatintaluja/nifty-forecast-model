#!/usr/bin/env python3
"""One command for a full daily run: fetch, model, page data, run history, checks.

This is the command the runbook points at. It does, in order:

  1. run        daily.py <mode>, and keep its output in runs/<date>-<mode>.txt
  2. log        append the run to daily_log.jsonl, which score_daily.py reads
  3. publish    make_publish.py writes web/data/nifty.json, the one file the page reads
  4. history    scripts/append_history.py adds the run to web/data/history.json
  5. checks     the field and range checks below, then the offline unit tests
  6. summary    what to check, and the git command that publishes it

It does not push. The last step prints the command, and that is a decision for the person
running it.

Usage:
  python3 run_daily.py morning        # before the 09:15 IST open
  python3 run_daily.py evening        # after the 15:30 IST close
  python3 run_daily.py morning --no-publish   # run and check, leave web/data alone
  python3 run_daily.py morning --no-tests     # skip the unit tests

A run needs one thing from the network: Yahoo Finance's chart endpoint, for the Nifty, the
India VIX and the six overnight inputs. It needs no key and no sign-in. If Yahoo is down or
rate-limits the request, daily.py retries three times and then stops; nothing is written and
no page is left claiming a forecast it does not have.
"""
import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
IST = timezone(timedelta(hours=5, minutes=30))
RUNS = HERE / "runs"
DAILY_LOG = HERE / "daily_log.jsonl"
LIVE = HERE / "web" / "data" / "nifty.json"


def run(cmd, echo=False):
    print("$ " + " ".join(str(c) for c in cmd))
    proc = subprocess.run([str(c) for c in cmd], cwd=HERE, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout + proc.stderr)
        raise SystemExit(f"run_daily: {cmd[1] if len(cmd) > 1 else cmd[0]} failed "
                         f"(exit {proc.returncode}); nothing was published")
    if echo and proc.stdout.strip():
        print("  " + proc.stdout.strip().replace("\n", "\n  "))
    return proc.stdout


def check_page_data(payload):
    """The checks that catch a run that would put a wrong number on the page."""
    problems = []
    spot = payload.get("spot", 0)
    levels = payload.get("levels", {})
    try:
        ordered = [levels[k] for k in ("5", "25", "50", "75", "95")]
    except KeyError as e:
        return [f"levels is missing {e}"]
    if not 5000 < spot < 60000:
        problems.append(f"spot {spot} is outside 5000..60000")
    if ordered != sorted(ordered) or len(set(ordered)) != 5:
        problems.append(f"levels are not increasing: {ordered}")
    width = (ordered[4] - ordered[0]) / spot if spot else 0
    if not 0.005 < width < 0.15:
        problems.append(f"5-95 width is {width:.2%} of spot, expected 0.5%..15% (it scales with VIX)")
    mid = (ordered[2] - spot) / spot if spot else 0
    if abs(mid) > 0.02:
        problems.append(f"median level is {mid:+.2%} from spot, expected within 2%")
    for key in ("p_fall1", "p_up"):
        v = payload.get(key)
        if not isinstance(v, int | float) or not 0 < v < 1:
            problems.append(f"{key} is {v!r}, expected a probability between 0 and 1")
    if payload.get("alert") not in (True, False):
        problems.append("alert is not a boolean")
    asof = payload.get("asof_close_date", "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", asof):
        problems.append(f"asof_close_date {asof!r} is not a date")
    elif asof > datetime.now(IST).strftime("%Y-%m-%d"):
        problems.append(f"asof_close_date {asof} is in the future")
    stale = payload.get("stale_after", "")
    try:
        if datetime.fromisoformat(stale) <= datetime.now(IST):
            problems.append(f"stale_after {stale} is already past: the page would open stale")
    except ValueError:
        problems.append(f"stale_after {stale!r} is not an ISO timestamp")
    for key in ("generated_at", "mode", "source", "normal_p_fall1", "normal_p_up"):
        if not payload.get(key):
            problems.append(f"{key} is missing")
    return problems


def append_daily_log(payload):
    """One line per run, the record score_daily.py scores once 20 morning runs exist."""
    if not DAILY_LOG.exists():
        DAILY_LOG.write_text("", encoding="utf-8")
    existing = [json.loads(line) for line in DAILY_LOG.read_text(encoding="utf-8").splitlines() if line.strip()]
    line = {"generated_at": payload["generated_at"], "mode": payload["mode"],
            "asof": payload["asof_close_date"], "spot": payload["spot"], "vix": payload["vix"],
            "p_fall1": payload["p_fall1"], "p_up": payload["p_up"]}
    # One record per mode per close: a re-run replaces that day's morning line rather than adding a
    # second one, so score_daily.py never scores the same close twice.
    kept = [r for r in existing if (r.get("mode"), r.get("asof")) != (line["mode"], line["asof"])]
    replaced = len(existing) - len(kept)
    with DAILY_LOG.open("w", encoding="utf-8") as fh:
        for r in [*kept, line]:
            fh.write(json.dumps(r) + "\n")
    print(f"  daily_log.jsonl: {len(kept) + 1} records"
          + (f" (replaced this close's earlier {line['mode']} run)" if replaced else ""))
    return len(kept) + 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Full daily run: model, page data, history, checks.")
    ap.add_argument("mode", nargs="?", default="morning", choices=["morning", "evening"],
                    help="morning before the open, evening after the close (default: morning)")
    ap.add_argument("--no-publish", action="store_true", help="leave web/data untouched")
    ap.add_argument("--no-tests", action="store_true", help="skip the unit tests")
    args = ap.parse_args(argv)

    started = datetime.now(IST)
    print(f"run_daily {args.mode} {started:%Y-%m-%d %H:%M} IST")

    RUNS.mkdir(exist_ok=True)
    out = run([sys.executable, "daily.py", args.mode])
    run_file = RUNS / f"{started:%Y-%m-%d}-{args.mode}.txt"
    run_file.write_text(out, encoding="utf-8")
    print(out.rstrip())
    print(f"  kept in {run_file.relative_to(HERE)}")

    if not args.no_publish:
        print("\npublish: make_publish.py")
        run([sys.executable, "make_publish.py", run_file, "--out", LIVE], echo=True)
        payload = json.loads(LIVE.read_text())
        print("\nlog: daily_log.jsonl")
        append_daily_log(payload)
        print("\nhistory: scripts/append_history.py")
        run([sys.executable, "scripts/append_history.py"], echo=True)
    else:
        payload = json.loads(LIVE.read_text())
        print("\n--no-publish: web/data left as it was; checking the payload already there")

    print("\nchecks")
    problems = check_page_data(payload)
    for p in problems:
        print(f"  FAIL  {p}")
    if not problems:
        print("  PASS  page data: probabilities, levels, dates and the stale cutoff all in range")
    if not args.no_tests:
        proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                              cwd=HERE, capture_output=True, text=True)
        tail = (proc.stderr or proc.stdout).strip().splitlines()[-1:]
        print(f"  {'PASS' if proc.returncode == 0 else 'FAIL'}  unit tests  {tail[0] if tail else ''}")

    print(f"\nsummary: {payload['mode']} run, as of the {payload['asof_close_date']} close "
          f"({payload['spot']:,.2f}, VIX {payload['vix']:.2f})")
    print(f"  P(fall >= 1%) {payload['p_fall1']:.1%} against a normal {payload['normal_p_fall1']:.0%}"
          f"   P(up) {payload['p_up']:.1%} against a normal {payload['normal_p_up']:.0%}")
    lv = payload["levels"]
    print(f"  close levels 5/25/50/75/95%: {lv['5']:,} / {lv['25']:,} / {lv['50']:,} / "
          f"{lv['75']:,} / {lv['95']:,}")
    print(f"  the page calls itself stale after {payload['stale_after']}")
    if not args.no_publish:
        print("\n  Publish (this is the step that makes it live):")
        print("    git add web/data/nifty.json web/data/history.json")
        print(f"    git commit -m \"{payload['mode'].capitalize()} run for {payload['asof_close_date']}\"")
        print("    git push")
    print(f"\nrun_daily: done in {(datetime.now(IST) - started).seconds}s"
          + ("" if not problems else "  -- THE CHECKS FAILED, do not publish until they pass"))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
