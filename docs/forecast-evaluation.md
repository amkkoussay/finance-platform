# Forecast model evaluation

## What changed

The forecast used to be a univariate ordinary least-squares trend
(month index -> total spend) over the last 6 months. It now uses, once at
least 12 usable months exist, a hand-written ridge regression over
`[intercept, trend, sin(month), cos(month)]` (intercept unpenalized,
`ridge_lambda` in `params.json`), so annual seasonality is modelled
instead of being read as trend. With shorter history it falls back to the
original linear trend. Leading zero months (before the first recorded
spend) are treated as missing data, not zero spending. The API response
names the model used (`model`, `usable_months`).

Parameters live in `params.json` at the repository root and are validated
at startup by `backend/project_config.py`. The secret key never lives
there; it stays in the environment.

## How it was compared

`backend/eval_forecast.py` runs a walk-forward one-step-ahead evaluation
on **labelled synthetic** monthly series (20 fixed seeds x 48 months,
known trend/seasonality/noise): train on months `[0, end)`, forecast month
`end`, expand. Metric: mean absolute error (MAE), lower is better.

| Scenario (synthetic) | OLS trend (before) | Current model |
|---|---|---|
| Trend + annual seasonality + noise | 86.3 | 33.2 |
| Trend + noise, no seasonality | 31.7 | 32.4 |
| Seasonality + strong noise | 103.4 | 73.3 |
| Seasonality + noise, no trend | 86.3 | 32.4 |

## Honest limits

- These are synthetic numbers. They show the seasonal model wins when
  seasonality exists and costs ~2% MAE when it does not; they are **not**
  production accuracy on real users.
- Real spending has shocks (job loss, one-off purchases) no trend model
  captures. Forecasts are arithmetic on recorded history, not financial
  advice.
- Measuring real accuracy would need held-out real user histories, which
  this project does not have.
