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
python -m unittest discover -s tests -v
```

Thirteen tests, all offline, no network. `tests/test_model.py` keeps a verbatim copy of
the maths as it was before it moved into `model.py` and asserts the moved version returns
the same numbers to twelve decimal places, so that refactor is checked rather than
trusted. The rest check the properties the model relies on (probabilities stay between 0
and 1, the fit recovers a real signal, the ROC area behaves at its endpoints, levels
widen with volatility) and the shape of `web/data/nifty.json`, the one file the outlook
page reads.

`.github/workflows/ci.yml` compiles the scripts and runs the tests on Python 3.10 and
3.12 for every push and pull request to `main`.

## Files

| File | What it does |
| --- | --- |
| `daily.py` | The daily model, the backtest, and the JSON line |
| `model.py` | The maths: the logistic fit, its predictions, the ROC area, the close levels |
| `score_daily.py` | Scores logged morning forecasts against the next close |
| `score_forecast.py` | Scores the one-year forecast when its horizon date arrives |
| `web/index.html` | Static outlook page for the latest daily run |
| `web/data/nifty.json` | The one data file the page reads; replace it to refresh |

## Not included

`daily_log.jsonl` and `forecast_log.csv` are operational records, not code, and are kept
out of this repo. Both scripts create and append them where they are run, so a fresh
clone starts with an empty record and nothing to score until it has been run for a while.

## Licence

MIT, see [LICENSE](LICENSE).
