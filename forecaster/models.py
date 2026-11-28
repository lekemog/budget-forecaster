"""Per-category forecasting with automatic model selection.

Each series is forecast by several candidate models. The winner is chosen by
rolling-origin backtest (walk-forward, one-step-ahead MAE), which is more
honest than picking on in-sample fit. Backtest errors are kept so the
scenario engine can bootstrap realistic uncertainty.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import ExponentialSmoothing

Forecaster = Callable[[np.ndarray, int], np.ndarray]


def _mean6(y: np.ndarray, h: int) -> np.ndarray:
    return np.repeat(y[-6:].mean(), h)


def _seasonal_naive(y: np.ndarray, h: int) -> np.ndarray:
    season = y[-12:]
    return np.array([season[i % 12] for i in range(h)])


def _holt_damped(y: np.ndarray, h: int) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fit = ExponentialSmoothing(y, trend="add", damped_trend=True, initialization_method="estimated").fit()
    return np.asarray(fit.forecast(h))


def _holt_winters(y: np.ndarray, h: int) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fit = ExponentialSmoothing(
            y, trend="add", damped_trend=True, seasonal="add", seasonal_periods=12,
            initialization_method="estimated",
        ).fit()
    return np.asarray(fit.forecast(h))


CANDIDATES: dict[str, tuple[Forecaster, int]] = {
    # name: (function, minimum history in months)
    "6-month average": (_mean6, 3),
    "Damped trend (Holt)": (_holt_damped, 8),
    "Seasonal naive": (_seasonal_naive, 13),
    "Holt-Winters seasonal": (_holt_winters, 26),
}


@dataclass
class SeriesForecast:
    name: str
    model: str
    history: np.ndarray
    forecast: np.ndarray
    errors: np.ndarray            # one-step backtest errors (actual - predicted)
    mae: float
    scores: dict[str, float] = field(default_factory=dict)

    @property
    def mape(self) -> float | None:
        level = np.abs(self.history[-len(self.errors):]).mean() if len(self.errors) else 0
        return float(self.mae / level) if level > 1e-9 else None


def _backtest(fn: Forecaster, y: np.ndarray, min_train: int, folds: int) -> np.ndarray:
    errs = []
    start = max(min_train, len(y) - folds)
    for t in range(start, len(y)):
        try:
            pred = fn(y[:t], 1)[0]
        except Exception:
            return np.array([])
        errs.append(y[t] - pred)
    return np.asarray(errs)


def forecast_series(name: str, y: np.ndarray, horizon: int, folds: int = 9) -> SeriesForecast:
    y = np.asarray(y, dtype=float)
    if len(y) < 3:
        f = np.repeat(y.mean() if len(y) else 0.0, horizon)
        return SeriesForecast(name, "Last value", y, f, np.zeros(1), 0.0)

    results: dict[str, np.ndarray] = {}
    for model, (fn, min_len) in CANDIDATES.items():
        if len(y) < min_len + 2:
            continue
        errs = _backtest(fn, y, min_len, folds)
        if len(errs):
            results[model] = errs

    scores = {m: float(np.abs(e).mean()) for m, e in results.items()}
    best = min(scores, key=scores.get) if scores else "6-month average"
    fn = CANDIDATES[best][0]
    fc = fn(y, horizon)
    # Spending and income can't go negative.
    fc = np.maximum(fc, 0.0)
    errs = results.get(best, np.zeros(1))
    return SeriesForecast(name, best, y, fc, errs, scores.get(best, 0.0), scores)


def forecast_matrix(monthly: pd.DataFrame, horizon: int) -> dict[str, SeriesForecast]:
    return {c: forecast_series(c, monthly[c].to_numpy(), horizon) for c in monthly.columns}
