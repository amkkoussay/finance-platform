"""Spending forecasts, hand-written in pure Python.

Two models, chosen by how much usable history exists:

* ``ridge_seasonal`` (>= min_months_for_ridge usable months): ridge
  regression over [intercept, trend, sin(month), cos(month)] so annual
  seasonality (holidays, summer, back-to-school) is modelled instead of
  being read as trend. The intercept is not penalized.
* ``linear_trend`` (shorter history): the original univariate ordinary
  least-squares fit, month index -> total spend.

No scikit-learn / pandas / numpy: those need compiled C/Fortran extensions
(BLAS, LAPACK) that are painful or impossible to build on Termux/ARM. The
ridge normal equations here are 4x4, solved by hand-written Gaussian
elimination. Model comparison on labelled synthetic data lives in
eval_forecast.py and docs/forecast-evaluation.md -- synthetic numbers,
not production accuracy, and not financial advice.
"""

import math

from constants import EXPENSE_CATEGORIES
from project_config import FORECAST_PARAMS
from services.analytics_service import AnalyticsService
from services.validation import ValidationError, validate_category, validate_user_exists
from models import db

HISTORY_MONTHS = FORECAST_PARAMS["history_months"]
FORECAST_HORIZON = FORECAST_PARAMS["horizon_months"]
MIN_MONTHS_FOR_TREND = FORECAST_PARAMS["min_months_for_trend"]
MIN_MONTHS_FOR_RIDGE = FORECAST_PARAMS["min_months_for_ridge"]
RIDGE_LAMBDA = FORECAST_PARAMS["ridge_lambda"]
TREND_THRESHOLD_RATIO = FORECAST_PARAMS["trend_threshold_ratio"]


def linear_regression(x_values, y_values):
    """Ordinary least-squares fit for y = slope * x + intercept.

    Pure Python, no external libraries. Returns (slope, intercept).
    If every x value is identical (zero variance) returns slope 0 and the
    mean of y as the intercept, instead of dividing by zero.
    """
    n = len(x_values)
    if n == 0:
        return 0.0, 0.0

    x_mean = sum(x_values) / n
    y_mean = sum(y_values) / n

    numerator = sum((x_values[i] - x_mean) * (y_values[i] - y_mean) for i in range(n))
    denominator = sum((x_values[i] - x_mean) ** 2 for i in range(n))

    if denominator == 0:
        return 0.0, y_mean

    slope = numerator / denominator
    intercept = y_mean - slope * x_mean
    return slope, intercept


def predict(slope, intercept, x):
    return slope * x + intercept


def seasonal_features(t, calendar_month):
    """[intercept, trend in years, sin, cos] for month index t."""
    angle = 2 * math.pi * (calendar_month - 1) / 12
    return [1.0, t / 12.0, math.sin(angle), math.cos(angle)]


def _solve_linear_system(matrix, vector):
    """Gaussian elimination with partial pivoting (small dense systems)."""
    n = len(vector)
    rows = [row[:] + [vector[i]] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(rows[r][col]))
        if abs(rows[pivot][col]) < 1e-12:
            raise ValueError("Singular system in ridge regression")
        rows[col], rows[pivot] = rows[pivot], rows[col]
        for r in range(n):
            if r != col and rows[r][col]:
                factor = rows[r][col] / rows[col][col]
                for k in range(col, n + 1):
                    rows[r][k] -= factor * rows[col][k]
    return [rows[i][n] / rows[i][i] for i in range(n)]


def ridge_regression(features, y_values, lam=RIDGE_LAMBDA):
    """Ridge fit; every coefficient except the intercept is penalized."""
    dim = len(features[0])
    matrix = [
        [
            sum(row[i] * row[j] for row in features)
            + (lam if i == j and i > 0 else 0.0)
            for j in range(dim)
        ]
        for i in range(dim)
    ]
    vector = [
        sum(row[i] * y for row, y in zip(features, y_values)) for i in range(dim)
    ]
    return _solve_linear_system(matrix, vector)


def _calendar_month(month_key):
    return int(month_key.split("-")[1])


def _next_calendar_month(month_key, horizon):
    year, month = (int(part) for part in month_key.split("-"))
    total = (year * 12 + (month - 1)) + horizon
    return total % 12 + 1


def forecast_series(history):
    """Forecast the next month from [{month, total}, ...] oldest first.

    Leading zero months are dropped before fitting: months before the
    user's first recorded spend are missing data, not zero spending.
    Returns (forecast, slope_per_month, model_name, usable_months).
    """
    usable = list(history)
    while usable and usable[0]["total"] <= 0:
        usable.pop(0)
    ys = [m["total"] for m in usable]
    if not ys:
        return 0.0, 0.0, "linear_trend", 0

    next_t = len(usable) + FORECAST_HORIZON - 1

    if len(usable) >= MIN_MONTHS_FOR_RIDGE:
        features = [
            seasonal_features(t, _calendar_month(m["month"]))
            for t, m in enumerate(usable)
        ]
        beta = ridge_regression(features, ys)
        next_month = _next_calendar_month(usable[-1]["month"], FORECAST_HORIZON)
        forecast = sum(
            b * f for b, f in zip(beta, seasonal_features(next_t, next_month))
        )
        return max(forecast, 0.0), beta[1] / 12.0, "ridge_seasonal", len(usable)

    xs = list(range(len(usable)))
    slope, intercept = linear_regression(xs, ys)
    forecast = max(predict(slope, intercept, next_t), 0.0)
    return forecast, slope, "linear_trend", len(usable)


def _trend_label(slope, y_mean):
    """Classify a slope as increasing/decreasing/stable relative to the
    average level of spending, so a $1/month drift on a $2000 budget reads
    as "stable" rather than "increasing"."""
    if y_mean == 0:
        threshold = 1.0
    else:
        threshold = max(abs(y_mean) * TREND_THRESHOLD_RATIO, 1.0)

    if slope > threshold:
        return "increasing"
    if slope < -threshold:
        return "decreasing"
    return "stable"


def _forecast_payload(history):
    forecast, slope, model, usable_months = forecast_series(history)
    ys = [m["total"] for m in history]
    y_mean = sum(ys) / len(ys) if ys else 0
    has_enough_data = sum(1 for y in ys if y > 0) >= MIN_MONTHS_FOR_TREND
    return {
        "history": history,
        "forecast_next_month": round(forecast, 2),
        "trend": _trend_label(slope, y_mean) if has_enough_data else "insufficient_data",
        "monthly_change": round(slope, 2),
        "model": model,
        "usable_months": usable_months,
    }


class PredictionService:
    @staticmethod
    def monthly_forecast(user_id):
        """Forecast next month's total expense from recent history."""
        validate_user_exists(user_id, db)
        history = AnalyticsService.get_monthly(user_id, HISTORY_MONTHS)
        return _forecast_payload(history)

    @staticmethod
    def category_forecast(user_id, category):
        """Forecast next month's spend in a single category."""
        validate_user_exists(user_id, db)
        validate_category(category)

        if category == "salary":
            raise ValidationError("Cannot forecast income categories")

        history = AnalyticsService.get_monthly_by_category(
            user_id, category, HISTORY_MONTHS
        )
        payload = _forecast_payload(history)
        payload.pop("monthly_change")
        return {"category": category, **payload}

    @staticmethod
    def recommendations(user_id, cut_percent=10):
        """"If you cut category X by cut_percent%, you'd save $Y/year."

        Ranked by projected annual savings, based on each category's most
        recent monthly total (falls back to the average of the available
        history if last month happened to be zero). Arithmetic on the
        user's own recorded spend, not financial advice.
        """
        validate_user_exists(user_id, db)

        recs = []
        for category in EXPENSE_CATEGORIES:
            history = AnalyticsService.get_monthly_by_category(
                user_id, category, HISTORY_MONTHS
            )
            totals = [m["total"] for m in history]
            if not any(totals):
                continue

            recent = totals[-1] if totals[-1] > 0 else (sum(totals) / len(totals))
            monthly_savings = recent * (cut_percent / 100)
            annual_savings = monthly_savings * 12

            if annual_savings <= 0:
                continue

            recs.append(
                {
                    "category": category,
                    "current_monthly_spend": round(recent, 2),
                    "cut_percent": cut_percent,
                    "estimated_monthly_savings": round(monthly_savings, 2),
                    "estimated_annual_savings": round(annual_savings, 2),
                }
            )

        recs.sort(key=lambda r: r["estimated_annual_savings"], reverse=True)
        return recs[:5]
