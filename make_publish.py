#!/usr/bin/env python3
"""Turn one daily.py run into the page's data file. Plumbing only: no model logic here.

Usage: python3 make_publish.py runs/2026-12-18-morning.txt [--out web/data/nifty.json]

Reads the captured stdout of daily.py and writes the JSON the nifty page fetches, including
stale_after: the moment the page should start calling itself stale, which is the close of the
next trading session after the run's as-of close (plus an hour for the evening publish to land).

NSE trading holidays, equities: NSE circular NSE/CMTR/71775 dated 12 Dec 2025. Verified both
ways against this index's own session history for 2026 (every listed holiday has no bar, and no
weekday in 2026 to date is missing a bar without being on the list). The 2027 list is published
by NSE each December; until it is, 2027 falls back to weekdays only.
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

NSE_HOLIDAYS = {
    '2026-01-26', '2026-03-03', '2026-03-26', '2026-03-31', '2026-04-03', '2026-04-14',
    '2026-05-01', '2026-05-28', '2026-06-26', '2026-09-14', '2026-10-02', '2026-10-20',
    '2026-11-10', '2026-11-24', '2026-12-25',
    # 2027, from NSE circular NSE/CMTR/78111 (22 Dec 2026); the same ten dates as BSE's notice.
    '2027-01-26', '2027-03-10', '2027-03-22', '2027-03-26', '2027-04-14',
    '2027-04-15', '2027-04-19', '2027-05-17', '2027-06-16', '2027-10-29',
}
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
CLOSE_HOUR, CLOSE_MINUTE, GRACE_MINUTES = 16, 0, 60


def is_session(day: dt.date) -> bool:
    return day.weekday() < 5 and day.isoformat() not in NSE_HOLIDAYS


def next_session_close_after(day: dt.date) -> dt.datetime:
    """Close time of the first trading session strictly after `day`, plus the publish grace."""
    nxt = day + dt.timedelta(days=1)
    for _ in range(30):
        if is_session(nxt):
            return dt.datetime(nxt.year, nxt.month, nxt.day, CLOSE_HOUR, CLOSE_MINUTE, tzinfo=IST) + dt.timedelta(minutes=GRACE_MINUTES)
        nxt += dt.timedelta(days=1)
    raise SystemExit(f'no trading session found within 30 days of {day}')


src = sys.argv[1] if len(sys.argv) > 1 else 'runs/latest.txt'
out = str(Path(__file__).resolve().parent / 'web' / 'data' / 'nifty.json')
if '--out' in sys.argv:
    out = sys.argv[sys.argv.index('--out') + 1]

with open(src) as fh:
    text = fh.read()

m = re.search(r'MODEL (\w+) \| data as of Nifty close (\d{4}-\d{2}-\d{2}) \(([\d,\.]+)\), VIX ([\d\.]+)', text)
if not m:
    sys.exit('could not parse the MODEL line from ' + src)
mode, asof, spot, vix = m.group(1), m.group(2), float(m.group(3).replace(',', '')), float(m.group(4))

m = re.search(r'Close levels 5/25/50/75/95%: ([\d,]+) / ([\d,]+) / ([\d,]+) / ([\d,]+) / ([\d,]+)', text)
if not m:
    sys.exit('could not parse the levels line from ' + src)
levels = {k: int(v.replace(',', '')) for k, v in zip(['5', '25', '50', '75', '95'], m.groups(), strict=False)}

norms = re.findall(r'normal ~(\d+)%', text)
normal_fall = int(norms[0]) / 100 if norms else 0.14
normal_up = int(norms[1]) / 100 if len(norms) > 1 else 0.53

line = [l for l in text.splitlines() if l.strip().startswith('{') and '"p_fall1"' in l]
if not line:
    sys.exit('could not find the JSON line in ' + src)
run = json.loads(line[-1])

asof_date = dt.date.fromisoformat(run.get('asof', asof))
payload = {
    'generated_at': dt.datetime.now(IST).replace(microsecond=0).isoformat(),
    'mode': run.get('mode', mode),
    'asof_close_date': asof_date.isoformat(),
    'spot': spot,
    'vix': vix,
    'p_fall1': run['p_fall1'],
    'p_up': run['p_up'],
    'normal_p_fall1': normal_fall,
    'normal_p_up': normal_up,
    'alert': bool(run.get('alert', False)),
    'levels': levels,
    'stale_after': next_session_close_after(asof_date).isoformat(),
    'source': 'daily.py {} (logistic model on 13 pre-open inputs, data from Yahoo Finance)'.format(run.get('mode', mode)),
}

import os

os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, 'w') as fh:
    fh.write(json.dumps(payload, indent=1) + '\n')
print('wrote {}: {} run, asof {}, P(fall>=1%) {:.1f}%, P(up) {:.1f}%, alert {}, stale_after {}'.format(
    out, payload['mode'], payload['asof_close_date'], payload['p_fall1'] * 100,
    payload['p_up'] * 100, payload['alert'], payload['stale_after']))
