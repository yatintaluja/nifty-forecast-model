#!/usr/bin/env python3
"""Assert that a container run produced page data worth publishing.

Run by .github/workflows/container.yml after the container has finished. It checks the files the page
reads, not that a command exited zero:

  - web/data/nifty.json carries every field the page needs, with sane values
  - the five close levels increase, and bracket the spot the way the model's own checks require
  - stale_after is in the future, so the page will not open already stale
  - web/data/history.json carries the run, keyed by the same run_id the page's tabs use
  - the run log says the job finished, and that its checks passed

Usage: python3 .github/scripts/assert_run.py <nifty.json> <history.json> <run.log> <label>
Exit 0 when every assertion holds, 1 otherwise, with one line per failure.
"""
import json
import sys
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
REQUIRED = ["generated_at", "mode", "asof_close_date", "spot", "vix", "p_fall1", "p_up",
            "levels", "alert", "stale_after"]
failures = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        failures.append(name)


def main(live_path, history_path, log_path, label):
    try:
        with open(live_path, encoding="utf-8") as fh:
            live = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f"FAIL  nifty.json parses  [{exc}]")
        return 1

    missing = [k for k in REQUIRED if k not in live]
    check("nifty.json carries every field the page reads", not missing, ",".join(missing))
    if missing:
        return 1

    check("mode is the run that was asked for", live["mode"] == label, live["mode"])
    levels = [live["levels"][k] for k in ("5", "25", "50", "75", "95")]
    spot = live["spot"]
    check("the five close levels increase", levels == sorted(levels) and len(set(levels)) == 5, str(levels))
    width = (levels[4] - levels[0]) / spot if spot else 0
    check("the 5-95 span is 0.5% to 15% of spot", 0.005 < width < 0.15, f"{width:.2%}")
    check("the median level is within 2% of spot", abs(levels[2] - spot) / spot < 0.02,
          f"{(levels[2] - spot) / spot:+.2%}")
    check("both probabilities are between 0 and 1",
          all(isinstance(live[k], int | float) and 0 < live[k] < 1 for k in ("p_fall1", "p_up")),
          f"p_fall1={live['p_fall1']} p_up={live['p_up']}")
    today = datetime.now(IST).date().isoformat()
    check("as of a close that has already happened", live["asof_close_date"] <= today,
          live["asof_close_date"])
    check("stale_after is still in the future",
          datetime.fromisoformat(live["stale_after"]) > datetime.now(IST), live["stale_after"])

    try:
        with open(history_path, encoding="utf-8") as fh:
            history = json.load(fh)["runs"]
    except (OSError, KeyError, ValueError) as exc:
        print(f"FAIL  history.json parses  [{exc}]")
        return 1
    generated = datetime.fromisoformat(live["generated_at"])
    run_id = f"{generated.astimezone(IST).date().isoformat()}-{live['mode']}"
    match = [r for r in history if r.get("run_id") == run_id]
    check(f"history carries {run_id}", bool(match), f"{len(history)} runs, none named {run_id}")
    if match:
        # Not the probabilities: a re-run of the same mode on the same day updates the live file and
        # leaves that day's history entry as the first run of that mode, which is the history
        # script's own guard. What has to agree is which run it is.
        check("the history record is for the same run",
              match[-1].get("mode") == live["mode"]
              and match[-1].get("asof_close_date") == live["asof_close_date"],
              json.dumps(match[-1]))

    try:
        with open(log_path, encoding="utf-8", errors="replace") as fh:
            log = fh.read()
    except OSError as exc:
        print(f"FAIL  run log readable  [{exc}]")
        return 1
    check("the job reported success", "JOB OK" in log)
    check("the run's own checks passed", log.count("  PASS  ") >= 2, f"{log.count('  PASS  ')} PASS lines")
    check("the run printed its summary", "\nsummary:" in log)

    if failures:
        print(f"\n{len(failures)} assertion(s) failed: {', '.join(failures)}")
        return 1
    print(f"\nall assertions hold: {run_id}, spot {spot:,.2f}, P(fall>=1%) {live['p_fall1']:.1%}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit("usage: assert_run.py <nifty.json> <history.json> <run.log> <label>")
    sys.exit(main(*sys.argv[1:]))
