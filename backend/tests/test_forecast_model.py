"""Unit tests for the ridge seasonal forecast and params loading.

No database, no network: pure functions on labelled synthetic series.
"""

import json
import math

import pytest

from project_config import load_params
from services.prediction_service import forecast_series, ridge_regression


def _history(totals, start_year=2024, start_month=1):
    history = []
    for i, total in enumerate(totals):
        offset = (start_month - 1) + i
        history.append(
            {
                "month": f"{start_year + offset // 12}-{offset % 12 + 1:02d}",
                "total": total,
            }
        )
    return history


def test_ridge_recovers_known_coefficients():
    features = [[1.0, float(i)] for i in range(10)]
    ys = [3.0 + 2.0 * i for i in range(10)]
    beta = ridge_regression(features, ys, lam=0.0)
    assert beta[0] == pytest.approx(3.0, abs=1e-6)
    assert beta[1] == pytest.approx(2.0, abs=1e-6)


def test_short_history_uses_linear_trend():
    forecast, slope, model, usable = forecast_series(
        _history([100, 150, 200, 250, 300, 350])
    )
    assert model == "linear_trend"
    assert usable == 6
    assert forecast == pytest.approx(400.0)
    assert slope == pytest.approx(50.0)


def test_long_seasonal_history_uses_ridge_and_tracks_season():
    # Two full years: base 800 + 4/month trend + 120 annual seasonality.
    totals = []
    for t in range(24):
        month = t % 12 + 1
        totals.append(800 + 4 * t + 120 * math.sin(2 * math.pi * (month - 1) / 12))
    forecast, slope, model, usable = forecast_series(_history(totals))
    # Next month is January (t=24): 800 + 96 + 0 = 896.
    assert model == "ridge_seasonal"
    assert usable == 24
    assert forecast == pytest.approx(896.0, abs=25.0)
    assert slope == pytest.approx(4.0, abs=2.0)


def test_leading_zero_months_are_missing_data_not_zero_spend():
    history = _history([0, 0, 0, 100, 150, 200, 250, 300, 350])
    forecast, _, model, usable = forecast_series(history)
    assert model == "linear_trend"
    assert usable == 6
    assert forecast == pytest.approx(400.0)


def test_empty_history_forecasts_zero():
    assert forecast_series(_history([0, 0, 0])) == (0.0, 0.0, "linear_trend", 0)


def test_params_defaults_and_validation(tmp_path):
    params = load_params(str(tmp_path / "missing.json"))
    assert params["min_months_for_ridge"] <= params["history_months"]

    bad = tmp_path / "params.json"
    bad.write_text(json.dumps({"forecast": {"ridge_lambda": -1}}))
    with pytest.raises(ValueError):
        load_params(str(bad))

    bad.write_text(json.dumps({"forecast": {"unknown_key": 1}}))
    with pytest.raises(ValueError):
        load_params(str(bad))

    bad.write_text(
        json.dumps(
            {"forecast": {"history_months": 6, "min_months_for_ridge": 12}}
        )
    )
    with pytest.raises(ValueError):
        load_params(str(bad))
