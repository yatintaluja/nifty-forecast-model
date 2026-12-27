# Nifty 50 forecast model

[![CI](https://github.com/yatintaluja/nifty-forecast-model/actions/workflows/ci.yml/badge.svg)](https://github.com/yatintaluja/nifty-forecast-model/actions/workflows/ci.yml)

Two small models in one Python repo, run every trading day.

1. **Daily model** (`daily.py`): the probability that the Nifty 50 falls 1% or more in
   the next session, the probability that it rises, and 5/25/50/75/95% close levels.
   A logistic regression on 13 pre-open inputs: Nifty 1-day and 5-day returns, distance
   from the 50-day average, 20-day realised volatility, India VIX, and overnight
   US and global inputs (S&P 500, Nasdaq, US 10-year, dollar index, USD/INR, Brent).
   Data comes from Yahoo Finance. An alert fires above 25%.
2. **One-year forecast**: an EPS-growth times PE projection, with a 2008-2025
   walk-forward residual check, logged with its quantiles and scored when the horizon
   arrives.

## Why it was built

To have a stated, checkable probability before the market opens, instead of a feeling.
The point is not the number on any one day; it is that every forecast is written down
with its inputs before the outcome is known, and then scored. A model that is wrong in
public and scored honestly is worth more than a confident one that is never checked.

## What it does not do

It is not a trading system and it does not tell anyone to buy or sell. The daily model
has skill only on next-session calls; it says nothing about next month. The one-year
number is a median with a wide range around it, and it is scored against a logged
reference, not presented as a target.

## Install

Python 3.9 or newer.

```bash
git clone <repo-url> nifty-forecast-model
cd nifty-forecast-model
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
```

## Run the daily model

One command does a full run: fetch, model, page data, history, checks.

```bash
python3 run_daily.py morning     # before the open
python3 run_daily.py evening     # after the close
```

[RUNBOOK.md](RUNBOOK.md) is the operational page: the pinned versions, the one network dependency and
what breaks when it is down, how to re-run a day without duplicating a record, the ranges a good run
sits in, what to do when a source changes shape, and what has to be true before a push. The steps
below are the same run, one at a time.


```bash
python daily.py morning     # before the NSE opens
python daily.py evening     # after the NSE close
python daily.py morning bt  # walk-forward backtest, 2017-2026
```

Output is four lines: data as of, P(fall >= 1%) with the flag (normal / elevated /
ALERT), P(up), and the five close levels. The last line is the same result as JSON.
`evening` uses the US session of the previous day, because that session has not closed
yet at the time the script runs.

Needs network access to `query1.finance.yahoo.com`. It sets a browser user agent, which
that endpoint expects; if Yahoo rate-limits you, the script retries three times and then
fails loudly rather than guessing a price.

## The market note

`analysis.py` writes the analysis the site publishes twice each trading day, at
https://nifty.yatintaluja.com/analysis/ - once before the 09:15 IST open and once after the
15:30 close. It is the cause-and-effect note around the model's number, not a second model.

It does not recompute anything the model publishes. It reads `web/data/nifty.json` and quotes
that run, and `run_analysis.py` fails the run if the two disagree.

What is in it, and how it is sourced:

- **Measured**, from the same Yahoo Finance endpoint the model uses: the Nifty and nine sector
  indices, India VIX, and seven global markets (S&P 500, Nasdaq, US 10-year, dollar index,
  USD/INR, Brent, gold).
- **Listed and linked**, from public RSS feeds: the day's headlines, each with its source, its
  time and a link. A headline is never turned into a claimed cause.
- **Inferred, and labelled as such**: the channel each measured move travels through (oil into
  the import bill, US yields into the discount rate, the rupee into exporter earnings), and a
  directional tilt that is a fixed rule over those moves. The rule is not the model and is not
  scored; the model's probability is.
- **Named gaps**: there is no FII/DII cash print, no analyst estimates and no positioning data in
  this pipeline, and the note says so on the page rather than implying otherwise.
- **Checked against itself**: each note names the session it is for, and the next one compares
  that call with what the session did, saying plainly when it was wrong.

```bash
python3 run_analysis.py pre-open     # before the open
python3 run_analysis.py post-close   # after the close
```

It writes `web/data/analysis.json` (the note the page opens on) and appends the record to
`web/data/analysis_history.json` (the notes behind the page's "earlier analyses"). Nothing is
pushed: `.github/workflows/analysis.yml` does that twice each trading day, through a pull request,
the same way the outlook data lands.

## The outlook page

`web/` holds a static page that shows the latest daily run: the two probabilities against
their normal readings, the five close levels, and a plain-language note on what the model
is. It reads `web/data/nifty.json` and nothing else, so it needs no server and no key.

```bash
python3 -m http.server 8000 --directory web
# -> http://localhost:8000/
```

**Refreshing it means replacing that one file.** After a run, write the JSON that
`daily.py` prints on its last line (or the same fields) to `web/data/nifty.json` and
commit it. The page shows the `generated_at` and `asof_close_date` from the file, so a
stale page says so rather than pretending to be live. Nothing else on the page is edited
by a refresh.

## Score it

```bash
python score_daily.py       # scores logged morning forecasts once 20+ are logged
python score_forecast.py    # scores the one-year forecast when its horizon date arrives
```

Both read the Nifty trailing PE history from `https://fairvalue.fyi/data/indices/nifty-50.csv`
and fall back to a local `ref/nifty_pe.csv` if the download fails. That file is not
committed; create it with `date,close` columns if you want the offline path.

## Tests

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v            # the maths and the data contract
pip install -r requirements-dev.txt
python -m playwright install chromium
python -m unittest discover -s tests/browser -v    # the page, in a real browser
```

The unit tests are offline and take well under a second. `tests/test_model.py` keeps a
verbatim copy of the maths as it was before it moved into `model.py` and asserts the moved
version returns the same numbers to twelve decimal places, so that refactor is checked
rather than trusted. `tests/test_precision.py` pins the published precision: probabilities
to three decimals, levels to whole index points, and the one-decimal percentage the page
prints. `tests/test_page_contract.py` reads the page's own script, works out which fields
it reads, and requires `web/data/nifty.json` to carry them, including the `stale_after`
cutoff that tells the page when the run has expired.

The browser tests serve a temporary copy of `web/` and swap the data file for fixtures, so
they do not depend on the day they run. They check the page renders at 1440 and 390 wide
with the right date, spot, probabilities and levels; that no `undefined` or `NaN` reaches a
reader; that a stale, missing or corrupt file is never shown as a current forecast; and
that an evening run is labelled preliminary.

`.github/workflows/ci.yml` runs both groups on every push and pull request to `main`: the
unit tests on Python 3.10 and 3.12, and the browser tests on 3.12 with headless Chromium.
Nothing in either job needs a secret or a paid runner.

## Files

| File | What it does |
| --- | --- |
| `run_daily.py` | One command for a full run: model, page data, history, checks |
| `RUNBOOK.md` | How to run it yourself, and what to check |
| `daily.py` | The daily model, the backtest, and the JSON line |
| `model.py` | The maths: the logistic fit, its predictions, the ROC area, the close levels |
| `score_daily.py` | Scores logged morning forecasts against the next close |
| `score_forecast.py` | Scores the one-year forecast when its horizon date arrives |
| `web/index.html` | Static outlook page for the latest daily run |
| `web/data/nifty.json` | The one data file the page reads; replace it to refresh |
| `web/_redirects` | Sends an unknown path to the page instead of a 404 |
| `tests/` | Unit tests for the maths and the data contract |
| `tests/browser/` | The page, rendered in headless Chromium |

## Not included

`daily_log.jsonl` and `forecast_log.csv` are operational records, not code, and are kept
out of this repo. Both scripts create and append them where they are run, so a fresh
clone starts with an empty record and nothing to score until it has been run for a while.

## Licence

MIT, see [LICENSE](LICENSE).
