"""Single source of truth for forecast parameters (params.json).

Loaded once at import. Search order: $PARAMS_PATH, ../params.json
(repository root), ./params.json (backend/). Invalid values fail loudly
at startup instead of silently forecasting with nonsense parameters.
The SECRET_KEY never lives in params.json -- it stays in the environment.
"""

import json
import os

_DEFAULTS = {
    "history_months": 18,
    "horizon_months": 1,
    "min_months_for_trend": 3,
    "min_months_for_ridge": 12,
    "ridge_lambda": 1.0,
    "trend_threshold_ratio": 0.02,
}

_RANGES = {
    "history_months": (3, 60),
    "horizon_months": (1, 12),
    "min_months_for_trend": (2, 24),
    "min_months_for_ridge": (6, 60),
    "ridge_lambda": (0.0, 1000.0),
    "trend_threshold_ratio": (0.0, 1.0),
}


def _candidate_paths():
    env_path = os.environ.get("PARAMS_PATH")
    if env_path:
        yield env_path
    here = os.path.dirname(os.path.abspath(__file__))
    yield os.path.join(here, "..", "params.json")
    yield os.path.join(here, "params.json")


def load_params(path=None):
    """Return validated forecast params, falling back to defaults."""
    data = {}
    paths = [path] if path else list(_candidate_paths())
    for candidate in paths:
        if candidate and os.path.isfile(candidate):
            with open(candidate, encoding="utf-8") as fh:
                data = json.load(fh).get("forecast", {})
            break

    params = dict(_DEFAULTS)
    for key, value in data.items():
        if key not in _DEFAULTS:
            raise ValueError(f"Unknown forecast parameter in params.json: {key}")
        low, high = _RANGES[key]
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError(f"forecast.{key} must be a number, got {value!r}")
        if not low <= value <= high:
            raise ValueError(
                f"forecast.{key}={value} outside allowed range [{low}, {high}]"
            )
        params[key] = value

    if params["min_months_for_ridge"] > params["history_months"]:
        raise ValueError(
            "forecast.min_months_for_ridge must not exceed history_months, "
            "otherwise the ridge model could never be used"
        )
    return params


FORECAST_PARAMS = load_params()
