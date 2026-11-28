import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from forecaster import Scenario, load_transactions, monthly_matrix, run, sample_transactions
from forecaster.api import app
from forecaster.data import DataError, INCOME
from forecaster.models import forecast_series


def test_load_handles_bank_export_without_category():
    csv = "Date,Description,Amount\n2025-01-03,TESCO STORES,-42.10\n2025-01-25,PAYROLL ACME,1200\n2025-01-09,Spotify,-10.99\n"
    tx = load_transactions(csv)
    assert set(tx["category"]) == {"Groceries", INCOME, "Subscriptions"}
    assert tx.loc[tx.category == INCOME, "amount"].iloc[0] == 1200


def test_spending_only_file_is_flipped_negative():
    tx = load_transactions("date,amount,category\n2025-01-01,10,Food\n2025-01-02,5,Food\n")
    assert (tx["amount"] < 0).all()


def test_bad_file_raises():
    try:
        load_transactions("foo,bar\n1,2\n")
    except DataError:
        return
    raise AssertionError("expected DataError")


def test_monthly_matrix_fills_gaps_and_reports_spending_positive():
    tx = sample_transactions(months=12)
    m = monthly_matrix(tx)
    assert (m.drop(columns=[INCOME]) >= 0).all().all()
    assert m.index.is_monotonic_increasing


def test_model_selection_prefers_seasonal_for_seasonal_series():
    t = np.arange(48)
    y = 100 + 40 * np.sin(2 * np.pi * t / 12)
    fc = forecast_series("x", y, 12)
    assert fc.model in {"Seasonal naive", "Holt-Winters seasonal"}
    assert np.allclose(fc.forecast, y[-12:], atol=5)


def test_monte_carlo_is_reproducible_and_ordered():
    m = monthly_matrix(sample_transactions())
    a = run(m, 6, Scenario(starting_balance=500), n_sims=1000)
    b = run(m, 6, Scenario(starting_balance=500), n_sims=1000)
    assert a["balance"] == b["balance"]
    bal = a["balance"]
    assert all(bal["p5"][i] <= bal["p50"][i] <= bal["p95"][i] for i in range(6))


def test_income_cut_lowers_end_balance():
    m = monthly_matrix(sample_transactions())
    base = run(m, 12, Scenario(), n_sims=500)["summary"]["expected_end_balance"]
    cut = run(m, 12, Scenario(income_change_pct=-20), n_sims=500)["summary"]["expected_end_balance"]
    assert cut < base


def test_api_round_trip():
    c = TestClient(app)
    csv = c.get("/api/sample.csv").text
    r = c.post("/api/analyse", json={"csv": csv, "horizon": 6, "savings_goal": 1000, "n_sims": 500})
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["months"]) == 6
    assert body["summary"]["prob_goal"] is not None
    assert c.post("/api/analyse", json={"csv": "x,y\n1,2"}).status_code == 422
