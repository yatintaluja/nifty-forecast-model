# Nifty 50 forecast model

Two models in one small Python repo, built in December 2026 and run every trading day.

1. **Daily model** (`daily.py`): probability that the Nifty 50 falls 1% or more in the next session, probability that it rises, and 5/25/50/75/95% close levels. Logistic regression on 13 pre-open inputs: Nifty 1-day and 5-day returns, distance from the 50-day average, 20-day realised volatility, India VIX, and overnight US/global inputs (S&P 500, Nasdaq, US 10-year, dollar index, USD/INR, Brent). Data comes from Yahoo Finance. An alert fires above 25%.
2. **One-year forecast**: an EPS-growth times PE projection with a 2008-2025 walk-forward residual check, logged with its quantiles and scored when the horizon arrives.

## Files

| File | What it does |
| --- | --- |
| `daily.py` | Runs the daily model. `python daily.py morning` (pre-open) or `python daily.py evening`; `python daily.py morning bt` runs the backtest |
| `score_daily.py` | Scores logged morning forecasts against the next close once 20+ are logged |
| `score_forecast.py` | Scores the one-year forecast when its horizon date arrives |

## Requirements

Python 3 with `numpy` and `pandas`. Network access to Yahoo Finance for `daily.py`, and to `fairvalue.fyi` for the PE history used by the scoring scripts.

`ref/nifty_pe.csv` (Nifty trailing PE history) is not committed. The scoring scripts download it and fall back to the local copy if the download fails, so create `ref/nifty_pe.csv` with `date,close` columns if you want the offline path.

## Not included

The model's own run logs (`daily_log.jsonl`, `forecast_log.csv`) are operational records, not code, and are kept out of this repo. Both scripts create and append them where they are run.

## Notes

These are estimates, not predictions of fact. The daily model has skill only on next-session calls. The one-year number is a median with a wide range and is scored against the logged reference of 28,150 for December 2027.
