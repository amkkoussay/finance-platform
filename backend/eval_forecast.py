"""Honest model comparison on labelled SYNTHETIC monthly spend series.

Walk-forward one-step-ahead evaluation: train on months [0, end), forecast
month `end`, expand. Compares the original univariate OLS trend model
against the current forecast_series() (ridge seasonal once >= 12 usable
months, OLS before that).

These are synthetic series with known trend/seasonality/noise, generated
here with fixed seeds. They show how the models behave when seasonality
exists or not; they are NOT production accuracy on real users and not
financial advice. Run: python eval_forecast.py
"""

import math
import random
import statistics

from services.prediction_service import forecast_series, linear_regression, predict

SEEDS = range(20)
MONTHS = 48
MIN_TRAIN = 12


def synthetic_series(seed, seasonal=120.0, trend=4.0, noise=35.0, base=800.0):
    rng = random.Random(seed)
    history = []
    for t in range(MONTHS):
        month = t % 12 + 1
        value = (
            base
            + trend * t
            + seasonal * math.sin(2 * math.pi * (month - 1) / 12 - 0.8)
            + rng.gauss(0, noise)
        )
        history.append(
            {"month": f"{2022 + t // 12}-{month:02d}", "total": round(max(value, 0.0), 2)}
        )
    return history


def walk_forward_mae(history):
    errors_baseline, errors_current = [], []
    for end in range(MIN_TRAIN, len(history)):
        train = history[:end]
        ys = [m["total"] for m in train]
        slope, intercept = linear_regression(list(range(end)), ys)
        baseline = max(predict(slope, intercept, end), 0.0)
        current, _, _, _ = forecast_series(train)
        actual = history[end]["total"]
        errors_baseline.append(abs(baseline - actual))
        errors_current.append(abs(current - actual))
    mae = lambda errs: sum(errs) / len(errs)
    return mae(errors_baseline), mae(errors_current)


SCENARIOS = {
    "seasonal (trend + annual seasonality + noise)": {},
    "no seasonality (trend + noise)": {"seasonal": 0.0},
    "strong noise (seasonal, noise x2.3)": {"noise": 80.0},
    "no trend (seasonality + noise)": {"trend": 0.0},
}


def main():
    print("Walk-forward one-step MAE, synthetic series, 20 seeds x 48 months")
    print(f"{'scenario':<48} {'OLS trend':>10} {'current':>10}")
    for name, kwargs in SCENARIOS.items():
        results = [walk_forward_mae(synthetic_series(seed, **kwargs)) for seed in SEEDS]
        baseline = statistics.mean(r[0] for r in results)
        current = statistics.mean(r[1] for r in results)
        print(f"{name:<48} {baseline:>10.1f} {current:>10.1f}")


if __name__ == "__main__":
    main()
