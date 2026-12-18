#!/usr/bin/env python3
"""Run the day's job on a schedule and answer for it.

The container's default mode. Two things run at once:

  a scheduler   waits for each time in RUN_TIMES (HH:MM:label, local time) and runs docker/job.sh
                with that label. At startup it catches up: if a scheduled time has already passed
                today and today's run is not recorded as successful, it runs immediately. That is
                what makes a restart at 10:00 still produce the day's feed instead of skipping it.
  a small HTTP  GET /health  200 when today's run succeeded, 503 with the reason when it did not
    server      GET /status  the last run's record and the next scheduled time, as JSON
                GET /         one line of plain text, for a browser or a bare curl

Environment: RUN_TIMES, HEALTH_PORT, GRACE_MINUTES, STATE_DIR, plus everything job.sh reads.
"""
import http.server
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import health  # noqa: E402 - the module beside this file

IST = timezone(timedelta(hours=5, minutes=30))
PORT = int(os.environ.get("HEALTH_PORT", "8080"))
STATE_DIR = Path(os.environ.get("STATE_DIR", "/state"))
LOCK = threading.Lock()


def log(message):
    print(f"[{datetime.now(IST):%Y-%m-%d %H:%M:%S}] {message}", flush=True)


def run_job(label):
    """Run one day's job, with its output kept in the state directory as well as on stdout."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(IST).strftime("%Y-%m-%d")
    logfile = STATE_DIR / f"job-{stamp}-{label}.log"
    log(f"starting the {label} run, log at {logfile}")
    with logfile.open("a", encoding="utf-8") as fh:
        fh.write(f"\n===== {datetime.now(IST).isoformat(timespec='seconds')} {label} =====\n")
        fh.flush()
        proc = subprocess.run([str(HERE / "job.sh"), label], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True)
        fh.write(proc.stdout)
    for line in proc.stdout.splitlines():
        print(line, flush=True)
    log(f"the {label} run finished with exit code {proc.returncode}")
    return proc.returncode


def succeeded_today(label):
    state = health.read_state() or {}
    return state.get("status") == "ok" and state.get("date") == datetime.now(IST).date().isoformat() \
        and state.get("label", "daily") == label


def next_due(now):
    """The next (datetime, label) after now, today or tomorrow."""
    times = health.scheduled_times()
    for hour, minute, label in times:
        candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate > now:
            return candidate, label
    hour, minute, label = times[0]
    return (now + timedelta(days=1)).replace(hour=hour, minute=minute, second=0, microsecond=0), label


def scheduler():
    while True:
        now = datetime.now(IST)
        due_now = []
        for hour, minute, label in health.scheduled_times():
            scheduled = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if now >= scheduled and not succeeded_today(label):
                due_now.append(label)
        if due_now:
            for label in due_now:
                try:
                    run_job(label)
                except Exception:
                    log("the job runner raised:\n" + traceback.format_exc())
            continue
        when, label = next_due(datetime.now(IST))
        wait = max(30.0, min(300.0, (when - datetime.now(IST)).total_seconds()))
        time.sleep(wait)


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, code, body, ctype="application/json"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/health":
            healthy, payload = health.evaluate()
            self._send(200 if healthy else 503, json.dumps({"healthy": healthy, **payload},
                                                           indent=1, default=str))
        elif path == "/status":
            when, label = next_due(datetime.now(IST))
            body = {"last_run": health.read_state(),
                    "next_run": {"at": when.isoformat(timespec="seconds"), "label": label},
                    "run_times": [f"{h:02d}:{m:02d}:{l}" for h, m, l in health.scheduled_times()]}
            self._send(200, json.dumps(body, indent=1, default=str))
        elif path == "/":
            healthy, payload = health.evaluate()
            self._send(200, f"{'healthy' if healthy else 'UNHEALTHY'}: {payload['reason']}\n",
                       "text/plain; charset=utf-8")
        else:
            self._send(404, json.dumps({"error": "not found", "paths": ["/health", "/status", "/"]}))

    def log_message(self, fmt, *args):
        log("http: " + fmt % args)


def main():
    log(f"scheduler up: RUN_TIMES={os.environ.get('RUN_TIMES', health.DEFAULT_RUN_TIMES)} "
        f"TZ={os.environ.get('TZ', 'unset')} PUBLISH={os.environ.get('PUBLISH', '0')} "
        f"FROM_DIR={os.environ.get('FROM_DIR', '(live)')}")
    thread = threading.Thread(target=scheduler, daemon=True, name="scheduler")
    thread.start()
    server = http.server.ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    log(f"health endpoint on :{PORT}/health")
    server.serve_forever()


if __name__ == "__main__":
    main()
