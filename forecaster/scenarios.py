"""Monte Carlo scenario engine.

Simulated months are built as  point forecast x scenario adjustments + noise,
where the noise is a *joint* bootstrap of the backtest errors: one historical
month of errors is drawn for all categories at once, so categories that tend
to move together (e.g. eating out and shopping in December) still do.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .data import INCOME
from .models import SeriesForecast, forecast_matrix


@dataclass
class OneOff:
    month: int          # 1 = first forecast month
    amount: float       # negative = cost, positive = windfall
    label: str = ""


@dataclass
class Scenario:
    starting_balance: float = 0.0
    income_change_pct: float = 0.0
    inflation_pct: float = 0.0                 # annual, applied to spending
    category_changes: dict[str, float] = field(default_factory=dict)  # pct per category
    one_offs: list[OneOff] = field(default_factory=list)
    savings_goal: float | None = None


def _residual_matrix(fcs: dict[str, SeriesForecast], cats: list[str]) -> np.ndarray:
    k = min(len(fcs[c].errors) for c in cats)
    k = max(k, 1)
    return np.column_stack([fcs[c].errors[-k:] if len(fcs[c].errors) >= k else np.zeros(k) for c in cats])


def run(monthly: pd.DataFrame, horizon: int, scenario: Scenario, n_sims: int = 5000, seed: int = 42) -> dict:
    if monthly.empty:
        raise ValueError("No monthly data to forecast.")
    horizon = int(np.clip(horizon, 1, 36))
    rng = np.random.default_rng(seed)
    fcs = forecast_matrix(monthly, horizon)
    cats = list(monthly.columns)
    expense_cats = [c for c in cats if c != INCOME]

    # Point forecasts with scenario adjustments, shape (horizon, n_cats)
    base = np.column_stack([fcs[c].forecast for c in cats])
    mult = np.ones_like(base)
    infl = (1 + scenario.inflation_pct / 100) ** (np.arange(1, horizon + 1) / 12)
    for j, c in enumerate(cats):
        if c == INCOME:
            mult[:, j] *= 1 + scenario.income_change_pct / 100
        else:
            mult[:, j] *= (1 + scenario.category_changes.get(c, 0.0) / 100) * infl
    adjusted = base * mult

    # Joint bootstrap of errors, scaled with the same multipliers.
    resid = _residual_matrix(fcs, cats)
    idx = rng.integers(0, len(resid), size=(n_sims, horizon))
    noise = resid[idx] * mult[None, :, :]
    sims = np.maximum(adjusted[None, :, :] + noise, 0.0)  # (n_sims, horizon, n_cats)

    sign = np.array([1.0 if c == INCOME else -1.0 for c in cats])
    net = (sims * sign).sum(axis=2)
    one_off = np.zeros(horizon)
    for o in scenario.one_offs:
        if 1 <= o.month <= horizon:
            one_off[o.month - 1] += o.amount
    net = net + one_off
    balance = scenario.starting_balance + np.cumsum(net, axis=1)

    pct = [5, 25, 50, 75, 95]
    bal_q = np.percentile(balance, pct, axis=0)
    net_q = np.percentile(net, pct, axis=0)
    start = monthly.index[-1] + 1
    months = [str(p) for p in pd.period_range(start, periods=horizon, freq="M")]

    went_negative = (balance < 0).any(axis=1)
    first_neg = np.where(went_negative, (balance < 0).argmax(axis=1), -1)
    result = {
        "months": months,
        "history": {
            "months": [str(p) for p in monthly.index],
            "income": monthly[INCOME].round(2).tolist() if INCOME in monthly else [0.0] * len(monthly),
            "spending": monthly[expense_cats].sum(axis=1).round(2).tolist(),
        },
        "balance": {f"p{p}": q.round(2).tolist() for p, q in zip(pct, bal_q)},
        "net": {f"p{p}": q.round(2).tolist() for p, q in zip(pct, net_q)},
        "categories": [
            {
                "name": c,
                "is_income": c == INCOME,
                "model": fcs[c].model,
                "mae": round(fcs[c].mae, 2),
                "mape": None if fcs[c].mape is None else round(fcs[c].mape, 3),
                "model_scores": {k: round(v, 2) for k, v in fcs[c].scores.items()},
                "history": monthly[c].round(2).tolist(),
                "forecast": adjusted[:, j].round(2).tolist(),
                "monthly_avg_forecast": round(float(adjusted[:, j].mean()), 2),
                "monthly_avg_last6": round(float(monthly[c].iloc[-6:].mean()), 2),
            }
            for j, c in enumerate(cats)
        ],
        "summary": {
            "expected_end_balance": round(float(np.median(balance[:, -1])), 2),
            "end_balance_p5": round(float(bal_q[0, -1]), 2),
            "end_balance_p95": round(float(bal_q[-1, -1]), 2),
            "prob_overdrawn": round(float(went_negative.mean()), 4),
            "median_first_overdrawn_month": (
                months[int(np.median(first_neg[went_negative]))] if went_negative.mean() >= 0.5 else None
            ),
            "avg_monthly_net": round(float(net.mean()), 2),
            "prob_goal": (
                None if scenario.savings_goal is None
                else round(float((balance[:, -1] >= scenario.savings_goal).mean()), 4)
            ),
            "n_sims": n_sims,
        },
    }
    return result
