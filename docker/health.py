#!/usr/bin/env python3
"""The run state the health signal reads, and the health verdict itself.

One small JSON file, rewritten by each run, so a monitor does not have to parse logs:

  $STATE_DIR/last_run.json
    {"date": "2026-12-18", "label": "daily", "status": "ok", "step": "done",
     "detail": "inputs=live publish=1", "started_at": "...", "updated_at": "..."}

`status` is running, ok or failed. `step` names where it stopped when it failed.

Two entry points, one module:

  python3 docker/health.py            exit 0 healthy, 1 unhealthy; prints the reason
  python3 docker/health.py --json     the same as JSON, for a monitor

Healthy means today's run happened and succeeded. Before the day's scheduled time there is nothing
to be healthy about yet, so a success from yesterday still counts until GRACE_MINUTES after the
scheduled time; after that, a missing or failed run is unhealthy. That is the difference between a
process that is up and a pipeline that is working.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_RUN_TIMES = "08:20:morning,16:45:evening"


def state_dir():
    return Path(os.environ.get("STATE_DIR", "/state"))


def read_state():
    path = state_dir() / "last_run.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def scheduled_times():
    """[(hour, minute, label)] from RUN_TIMES, 'HH:MM:label' entries, earliest first."""
    raw = os.environ.get("RUN_TIMES", DEFAULT_RUN_TIMES)
    out = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        parts = item.split(":")
        if len(parts) < 2:
            raise SystemExit(f"health: RUN_TIMES entry {item!r} is not HH:MM[:label]")
        hour, minute = int(parts[0]), int(parts[1])
        label = parts[2] if len(parts) > 2 else "daily"
        out.append((hour, minute, label))
    if not out:
        raise SystemExit("health: RUN_TIMES is empty")
    return sorted(out)


def evaluate(now=None):
    """(healthy, payload). Payload is what /health and the CLI print."""
    now = now or datetime.now(IST)
    today = now.date().isoformat()
    state = read_state()
    payload = {
        "now": now.isoformat(timespec="seconds"),
        "today": today,
        "state": state,
        "run_times": [f"{h:02d}:{m:02d}:{label}" for h, m, label in scheduled_times()],
        "grace_minutes": int(os.environ.get("GRACE_MINUTES", "90")),
    }

    if state is None:
        payload["reason"] = ("no run recorded yet: the state file is missing. If the container just "
                             "started, it catches up the day's run within a minute")
        return False, payload

    if state.get("status") == "failed":
        payload["reason"] = (f"the run for {state.get('date')} failed at step "
                             f"'{state.get('step')}': {state.get('detail')}")
        return False, payload

    if state.get("status") == "running":
        started = state.get("started_at") or ""
        payload["reason"] = (f"a run started at {started} is still going: the answer to "
                             f"\"did today's run happen\" is not known yet")
        return False, payload

    if state.get("date") == today:
        payload["reason"] = "today's run succeeded"
        return True, payload

    # No success today. Healthy only if we are not yet due: the earliest scheduled time plus grace.
    hour, minute, _ = scheduled_times()[0]
    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0) + timedelta(
        minutes=int(os.environ.get("GRACE_MINUTES", "90")))
    if now < due:
        payload["reason"] = (f"not due yet: the last success was {state.get('date')} and today's run "
                             f"is expected by {due.strftime('%H:%M')} IST")
        return True, payload
    payload["reason"] = (f"no run today: the last success was {state.get('date')}, and today's "
                         f"deadline was {due.strftime('%H:%M')} IST")
    return False, payload


def main(argv=None):
    ap = argparse.ArgumentParser(description="Report whether today's run happened.")
    ap.add_argument("--json", action="store_true", help="print the verdict as JSON")
    args = ap.parse_args(argv)
    healthy, payload = evaluate()
    if args.json:
        print(json.dumps({"healthy": healthy, **payload}, indent=1, default=str))
    else:
        print(f"{'healthy' if healthy else 'UNHEALTHY'}: {payload['reason']}")
    return 0 if healthy else 1


if __name__ == "__main__":
    sys.exit(main())
