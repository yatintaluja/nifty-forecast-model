# Runbook: running the Nifty forecast yourself

One command does a full run. This page says what it needs, what it does, what to check, and what to
do when something upstream changes.

The model has one external dependency: Yahoo Finance's public chart endpoint. It needs no key, no
account and no Indian broker feed. There is no NSE file to download and no FII or DII print to
collect: the thirteen inputs are the Nifty, the India VIX and six overnight markets, all prices.

## What a run is

A run fetches prices, fits the logistic model on the full history, and writes the files the page
reads:

| File | What it is | Committed |
|---|---|---|
| `web/data/nifty.json` | the run the page opens on: probabilities, five close levels, the stale cutoff | yes, this is the publish |
| `web/data/history.json` | every run, one record each, behind the page's tabs | yes, this is the record |
| `runs/<date>-<mode>.txt` | the raw output of the run | no, gitignored |
| `daily_log.jsonl` | one record per mode per close, which `score_daily.py` scores | no, gitignored |

`daily.py` holds the model and `model.py` the maths; neither is changed by anything here.
`run_daily.py` calls them in the order the production run does and then checks the result.

## 1. What to install

| Need | Version | Why |
|---|---|---|
| Python | 3.9 or newer | CI runs 3.10 and 3.12 |
| numpy | `numpy==2.2.6` | the fit and the quantiles |
| pandas | `pandas==2.3.3` | price alignment across eight symbols |
| playwright + Chromium | `playwright==1.66.0` | only for the page tests, not for a run |
| ruff | `ruff==0.8.6` | lint, not for a run |

```bash
python3 -m venv .venv && . .venv/bin/activate
python3 -m pip install -r requirements.txt          # numpy and pandas, pinned
python3 -m pip install -r requirements-dev.txt      # adds playwright and ruff, for the tests only
```

The pins matter: numpy 2.2.6 and pandas 2.3.3 are what the published numbers were produced on. A
different major version can change a quantile in the fourth decimal, which is enough to move a close
level by a point.

## 2. Network dependencies

One source, eight symbols.

| What | Where | If it is down | If it changes shape |
|---|---|---|---|
| Yahoo Finance chart endpoint, daily bars | `query1.finance.yahoo.com/v8/finance/chart/<symbol>` | `daily.py` retries three times, then raises. Nothing is written, so no page is left claiming a forecast it does not have | a different JSON shape raises `KeyError` on `chart`/`result`/`indicators` before anything is printed |
| The symbols | `%5ENSEI` Nifty 50, `%5EINDIAVIX` India VIX, `%5EGSPC` S&P 500, `%5EIXIC` Nasdaq, `%5ETNX` US 10-year yield, `DX-Y.NYB` dollar index, `INR%3DX` USD/INR, `BZ%3DF` Brent | one dead symbol is the worst case, see below | a renamed or delisted symbol returns an empty series, which empties the training set and prints `nan` probabilities. The checks in `run_daily.py` then fail the run |
| `fairvalue.fyi/data/indices/nifty-50.csv` | the scoring scripts only, not a daily run | `score_daily.py` and `score_forecast.py` print `refresh failed` and fall back to `ref/nifty_pe.csv`, which is not in the repository | these scripts are for reviewing the record, not for publishing, so a failure here never touches the page |

What each input is used for, so you know what a breakage costs:

- **Nifty** (`%5ENSEI`): the close the levels are built from, the returns and the 50-day average.
  Without it there is no forecast at all.
- **India VIX** (`%5EINDIAVIX`): the volatility that sets the width of the five close levels, and one
  of the thirteen features. If it is missing the levels collapse to zero width and the run fails its
  checks.
- **S&P 500, Nasdaq, US 10-year, dollar index, USD/INR, Brent**: the overnight inputs. These are why
  the model has any skill at all for the next session. A missing one empties the training set rather
  than silently dropping a feature, which is deliberate: the model is fitted on all thirteen every
  run.

Two behaviours worth knowing, because they look like bugs and are not:

- Yahoo sometimes leaves the latest daily bar blank until well after the close. `daily.py` fills it
  from the feed's own `regularMarketPrice`, but only outside market hours. If the "data as of" date
  is a session behind, that is the branch to look at.
- In `evening` mode the US session of the same date has not closed yet, so the script shifts the US
  series by one day and uses the previous session. `morning` uses the last closed US session.

## 3. The commands

### A normal run

```bash
git clone https://github.com/yatintaluja/nifty-forecast-model
cd nifty-forecast-model
python3 -m venv .venv && . .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 run_daily.py morning
```

`morning` before the 09:15 IST open, `evening` after the 15:30 IST close. Each run takes a few
seconds: it fetches eight symbols and fits two logistic regressions on the full history.

What it does, step by step, if you would rather run them yourself:

```bash
python3 daily.py morning > runs/2026-12-18-morning.txt
python3 make_publish.py runs/2026-12-18-morning.txt      # writes web/data/nifty.json
python3 scripts/append_history.py                        # adds the run to history.json
python3 -m unittest discover -s tests -v                 # the offline tests
```

Variations:

```bash
python3 run_daily.py evening                # after the close
python3 run_daily.py morning --no-publish   # model and checks only, web/data untouched
python3 run_daily.py morning --no-tests     # skip the unit tests
python3 daily.py morning bt                 # the 2017-2026 walk-forward backtest
```

### Re-running a day

Run the same command again. It is safe:

- `web/data/nifty.json` is overwritten, not appended to. One live run at a time.
- `scripts/append_history.py` keys each record on `run_id`, which is the IST date plus the mode
  (`2026-12-18-morning`). A second run of the same mode on the same day finds the record already
  there and leaves it alone, so history cannot grow a duplicate or reorder itself.
- `daily_log.jsonl` keeps one record per mode per close: a re-run replaces that close's earlier
  record, so `score_daily.py` never scores the same close twice.
- `runs/` keeps every raw output, named by date and mode, so a re-run overwrites that file. Keep the
  earlier output elsewhere if you need it.

The morning and evening runs of one day are different records and both are kept. They are not the
same forecast: the evening run sees the day's own close.

### Scoring the record

```bash
python3 score_daily.py       # the morning forecasts, once 20 are logged
python3 score_forecast.py    # the one-year forecast, when its horizon date arrives
```

`score_daily.py` scores the morning runs only, because the evening run is preliminary. Both need
`daily_log.jsonl` or `forecast_log.csv`, which are local: a fresh clone has nothing to score until it
has been run for a few weeks.

## 4. A good run, and a broken one

A good run prints the model's four lines, then the publish, log and history steps, then `PASS` on the
page-data checks and on the unit tests. Check these.

| Check | Good | Broken |
|---|---|---|
| Data as of | the last NSE session's close, yesterday for a morning run | older than that: Yahoo has not published the bar, or a holiday list is wrong |
| Spot | within a few percent of the last close you know | thousands away: a bad bar or the wrong symbol |
| VIX | 10 to 30 in normal markets, 8 to 60 at the extremes | 0 or 100: the VIX series failed to load |
| P(fall >= 1%) | 0.01 to 0.40. The 18 runs to 18 December 2026 sat between 0.030 and 0.244, against a normal 0.14 | above 0.60, or `nan`: a feature is empty |
| P(up) | 0.20 to 0.90, normally near 0.50 | `nan`, or P(up) plus P(fall) wildly out of step with a flat day |
| The five close levels | strictly increasing, and the 5-95 span is 1.5% to 6% of spot. It was 2.5% to 2.6% at VIX 14-15, wider when VIX rises | equal values, out of order, or a span under 0.5%: VIX did not load |
| The median level | within 1% of spot on a quiet day | far from spot: the quantiles or the VIX are wrong |
| `stale_after` | the close of the next session plus an hour, in the future | in the past: the page opens stale, which means the run is for an old close or the holiday list is wrong |
| The unit tests | `OK` | a failure means the maths moved, which is a code change, not a data problem |

`run_daily.py` runs the middle of that table itself and exits non-zero rather than leaving a page
that looks fine and is wrong. The ranges are the ones its `check_page_data` enforces.

One thing that is not a bug: the model refits on the full history every run and keeps no saved
weights. Two runs on identical inputs a month apart can give slightly different probabilities,
because the history behind the fit has grown. That is the design, and it is why the run is written
down with its inputs on the day it is made.

## 5. When a source changes shape

Written for someone who has not read the code.

**Yahoo stops answering.** Symptom: `HTTPError 429` or `401`, three times, then the run stops before
printing anything. A 429 is rate limiting: wait a few minutes. A 401 or a redirect to a consent page
is the endpoint changing its terms, and the fix is in `get()` at the top of `daily.py`: the request
sets a browser user agent and reads `chart.result[0]`. Compare what the browser shows at

```
https://query1.finance.yahoo.com/v8/finance/chart/%5ENSEI?period1=1000000000&period2=1896600000&interval=1d
```

with what the script parses. If the shape changed, that function is the only place to change.

**One symbol dies.** Symptom: `nan` probabilities, or a spot of 0, or levels that are all equal. The
symbol is in the `dict(spx=..., ndq=..., tnx=..., dxy=..., fx=..., oil=...)` line in `daily.py`. Test
one symbol on its own:

```bash
curl -s -A 'Mozilla/5.0' 'https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB?period1=1000000000&period2=1896600000&interval=1d' | head -c 200
```

An empty result or a `"chart":{"result":null}` is a delisted or renamed symbol. Find the current one
on Yahoo, change it in that dict, and re-run. Do not delete the feature: the model is fitted on all
thirteen, and dropping one silently changes what the probabilities mean.

**The NSE holiday list goes stale.** This is the one scheduled maintenance item. `make_publish.py`
carries `NSE_HOLIDAYS` for 2026 so it can work out when the page should start calling itself stale.
NSE publishes the next year's list each December. Until the 2027 dates are added, 2027 falls back to
weekdays only, which means a 2027 holiday is treated as a trading session and `stale_after` lands a
day late: the page would keep showing a forecast as current through a day the market was shut. Add
the dates to `NSE_HOLIDAYS` in `make_publish.py` when NSE publishes them.

**The page shows the wrong thing but the run looked fine.** The page reads `web/data/nifty.json` and
nothing else. Open it:

```bash
python3 -c "import json;print(json.dumps(json.load(open('web/data/nifty.json')),indent=1))"
```

If the file is right and the page is wrong, the page is stale in the browser cache or the deploy has
not landed; `python3 .github/scripts/verify-live.py https://nifty.yatintaluja.com web` compares the
served bytes with the committed ones.

## 6. How the publish works

The page reads **`web/data/nifty.json`** for the run it opens on, and **`web/data/history.json`** for
the runs behind its tabs. Nothing else on the page is edited by a run.

```js
// web/index.html fetches data/nifty.json relative to the page
```

What has to be true before a push:

1. The run printed `PASS` for the page-data checks and for the unit tests. `run_daily.py` exits
   non-zero when either fails.
2. `asof_close_date` is the last session that actually closed. A run for a close two sessions old
   makes the page confidently wrong.
3. `stale_after` is in the future, and is the next session's close plus the publish grace. This is
   what stops the page from showing an old forecast as current.
4. `mode` is right: a `morning` run is the forecast for the session about to open; an `evening` run is
   labelled preliminary on the page.
5. `web/data/history.json` carries the same run, in the same commit. The two files disagreeing is a
   question a reader cannot answer.

The publish itself, one commit for the run and its history entry:

```bash
git add web/data/nifty.json web/data/history.json
git commit -m "Morning run for 2026-12-17"
git push
```

Cloudflare Pages deploys the committed `web/` directory. To confirm what is live:

```bash
curl -s https://nifty.yatintaluja.com/data/nifty.json | head -5
python3 .github/scripts/verify-live.py https://nifty.yatintaluja.com web
```

The second is what the scheduled `verify-live` workflow runs daily: it compares the bytes the site
serves with the committed files and prints every difference. It strips the analytics snippet
Cloudflare injects, and nothing else.

## 7. Load-bearing and cosmetic

**Load-bearing** (a wrong value is a wrong number on a public page):

- `spot`, `asof_close_date` and `vix` in `nifty.json`: every level is computed from them.
- `p_fall1` and `p_up`: the two numbers the page leads with. `alert` is derived from `p_fall1 > 0.25`.
- `levels`: the five close levels, which must be increasing and must bracket the spot sensibly.
- `stale_after`: decides whether the page shows the forecast or its staleness banner.
- `mode`: decides whether the page calls the run preliminary.
- The eight symbols and the thirteen features in `daily.py`, and the ridge penalty (`l2=50.0`) in
  `model.py`. These are the model.

**Cosmetic** (safe to be wrong, and the page does not depend on them):

- `generated_at`: the timestamp of the run, shown as "as of". It does not enter any calculation.
- `normal_p_fall1` and `normal_p_up`: the long-run base rates the page shows beside the forecast, for
  comparison only.
- `source`: the one-line description of what produced the file.
- `runs/` and the raw text: a debugging aid.

## 8. If something goes wrong

| Symptom | Cause | What to do |
|---|---|---|
| `HTTPError 429` | Yahoo rate limiting | wait a few minutes and run again; do not loop on it |
| `KeyError: 'chart'` | Yahoo changed the response shape | compare the URL in section 5 with what `get()` parses |
| `nan` in the probabilities | a symbol returned nothing | test the eight symbols one at a time, fix the dead one |
| `the page calls itself stale after <past time>` | the run is for an old close, or a holiday was treated as a session | check `asof_close_date`; update `NSE_HOLIDAYS` |
| `could not parse the MODEL line` from `make_publish` | the run file is truncated or was not produced by `daily.py` | re-run `daily.py` and pass the file it wrote |
| `2026-12-18-morning is already in web/data/history.json` | the run is already recorded, which is the normal result of a re-run | nothing; it is the guard working |
| The page shows an old run | the deploy has not landed, or the browser cached the JSON | check the `curl` above, then `verify-live.py` |

## Files this runbook added

| File | What it is |
|---|---|
| `run_daily.py` | the one command: model, page data, history, checks, summary |
| `RUNBOOK.md` | this page |

`make_publish.py` changed one line: its default output path was a directory on the machine the model
was built on, and is now `web/data/nifty.json` inside the repository, so a fresh clone writes to the
right place without being told. No model code, weight or published number changed.
