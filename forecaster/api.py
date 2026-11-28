"""HTTP API and static frontend."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .data import DataError, load_transactions, monthly_matrix, sample_transactions
from .scenarios import OneOff, Scenario, run

app = FastAPI(title="Budget Forecaster", version="1.0.0")
WEB = Path(__file__).resolve().parent.parent / "web"


class OneOffIn(BaseModel):
    month: int = Field(ge=1, le=36)
    amount: float
    label: str = ""


class AnalyseRequest(BaseModel):
    csv: str | None = Field(None, description="Raw CSV text. Omit to use the sample dataset.")
    horizon: int = Field(12, ge=1, le=36)
    starting_balance: float = 0.0
    income_change_pct: float = Field(0.0, ge=-100, le=500)
    inflation_pct: float = Field(0.0, ge=-20, le=50)
    category_changes: dict[str, float] = {}
    one_offs: list[OneOffIn] = []
    savings_goal: float | None = None
    n_sims: int = Field(5000, ge=200, le=20000)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/sample.csv", response_class=PlainTextResponse)
def sample_csv():
    df = sample_transactions()
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")
    return df.to_csv(index=False)


@app.post("/api/analyse")
def analyse(req: AnalyseRequest):
    try:
        tx = load_transactions(req.csv) if req.csv else sample_transactions()
        monthly = monthly_matrix(tx)
    except DataError as exc:
        raise HTTPException(422, str(exc)) from exc
    if len(monthly) < 3:
        raise HTTPException(422, "Need at least 3 full months of transactions to forecast.")
    scenario = Scenario(
        starting_balance=req.starting_balance,
        income_change_pct=req.income_change_pct,
        inflation_pct=req.inflation_pct,
        category_changes=req.category_changes,
        one_offs=[OneOff(o.month, o.amount, o.label) for o in req.one_offs],
        savings_goal=req.savings_goal,
    )
    out = run(monthly, req.horizon, scenario, n_sims=req.n_sims)
    out["dataset"] = {
        "source": "upload" if req.csv else "sample",
        "transactions": int(len(tx)),
        "first": tx["date"].min().strftime("%Y-%m-%d"),
        "last": tx["date"].max().strftime("%Y-%m-%d"),
        "months": int(len(monthly)),
    }
    return out


if WEB.exists():
    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
