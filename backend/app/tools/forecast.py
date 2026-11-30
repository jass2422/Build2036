"""Cash forecasting with statsmodels (simple exponential smoothing).

Forecasts are numeric outputs from a statistical model, never from an LLM.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

import numpy as np

try:
    from statsmodels.tsa.holtwinters import SimpleExpSmoothing
except Exception:  # optional dependency
    SimpleExpSmoothing = None

from app.tools.sql_facts import connect


def _load_history(db_path: str | Path | None = None) -> list[float]:
    with connect(db_path) as conn:
        rows = conn.execute("SELECT net_cash FROM cash_flows ORDER BY flow_date").fetchall()
    return [float(row[0]) for row in rows]


def _error_metrics(actual: np.ndarray, fitted: np.ndarray) -> tuple[float, float]:
    residual = actual - fitted
    rmse = float(np.sqrt(np.mean(np.square(residual))))
    mask = actual != 0
    if mask.any():
        mape = float(np.mean(np.abs(residual[mask] / actual[mask])) * 100.0)
    else:
        mape = 0.0
    return round(rmse, 2), round(mape, 2)


def forecast_cash_30d(
    history: Sequence[float] | None = None,
    *,
    horizon: int = 30,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Forecast daily net cash for ``horizon`` days (default 30).

    Returns forecast values plus in-sample RMSE and MAPE as error metrics.
    """
    if horizon <= 0:
        raise ValueError("horizon must be positive")
    values = list(history) if history is not None else _load_history(db_path)
    if len(values) < 2:
        raise ValueError("need at least two observations to forecast cash")

    series = np.asarray(values, dtype=float)
    if SimpleExpSmoothing is not None:
        try:
            model = SimpleExpSmoothing(series, initialization_method="estimated")
            fit = model.fit(optimized=True)
            forecast = np.asarray(fit.forecast(horizon), dtype=float)
            fitted = np.asarray(fit.fittedvalues, dtype=float)
            method = "simple_exp_smoothing"
        except Exception:
            level = float(np.mean(series[-3:]))
            forecast = np.full(horizon, level, dtype=float)
            fitted = np.full_like(series, level)
            method = "fallback_mean"
    else:
        level = float(np.mean(series[-3:]))
        forecast = np.full(horizon, level, dtype=float)
        fitted = np.full_like(series, level)
        method = "fallback_mean"

    rmse, mape = _error_metrics(series, fitted)
    return {
        "method": method,
        "horizon": horizon,
        "forecast": [round(float(value), 2) for value in forecast],
        "projected_total": round(float(np.sum(forecast)), 2),
        "rmse": rmse,
        "mape": mape,
    }
