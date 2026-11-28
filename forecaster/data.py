"""Loading, cleaning and aggregating transaction data."""
from __future__ import annotations

import io

import numpy as np
import pandas as pd

INCOME = "Income"

_DATE_COLS = ("date", "transaction date", "posted date", "completed date", "started date")
_AMOUNT_COLS = ("amount", "value", "amount (eur)", "amount (gbp)")
_CATEGORY_COLS = ("category", "type", "group")
_DESC_COLS = ("description", "details", "merchant", "name", "narrative")


class DataError(ValueError):
    """Raised when uploaded data can't be interpreted."""


def _pick(columns: dict[str, str], options: tuple[str, ...]) -> str | None:
    for opt in options:
        if opt in columns:
            return columns[opt]
    return None


# Keyword rules used when a bank export has no category column.
_KEYWORDS = {
    "Rent": ["rent", "landlord", "residence", "halls"],
    "Groceries": ["tesco", "lidl", "aldi", "dunnes", "supervalu", "spar", "centra", "grocer"],
    "Transport": ["leap", "irish rail", "dublin bus", "luas", "uber", "bolt", "freenow", "fuel", "circle k"],
    "Eating out": ["deliveroo", "just eat", "mcdonald", "restaurant", "cafe", "coffee", "starbucks", "bar"],
    "Subscriptions": ["spotify", "netflix", "apple.com", "disney", "prime", "icloud", "gym"],
    "Utilities": ["electric", "bord gais", "energia", "eir", "vodafone", "three", "virgin"],
    "Shopping": ["amazon", "penneys", "primark", "zara", "asos", "argos"],
    INCOME: ["salary", "payroll", "wages", "grant", "susi", "refund"],
}


def categorise(description: str, amount: float) -> str:
    d = str(description).lower()
    for cat, words in _KEYWORDS.items():
        if any(w in d for w in words):
            return cat
    return INCOME if amount > 0 else "Other"


def load_transactions(source: str | io.IOBase | pd.DataFrame) -> pd.DataFrame:
    """Return a clean frame with columns date, amount, category.

    Convention: income is positive, spending is negative. If every amount is
    positive and there is no Income category we assume the file lists
    spending only and flip the sign.
    """
    if isinstance(source, pd.DataFrame):
        raw = source.copy()
    else:
        if isinstance(source, str):
            source = io.StringIO(source)
        try:
            raw = pd.read_csv(source)
        except Exception as exc:  # pragma: no cover - pandas message is enough
            raise DataError(f"Couldn't read CSV: {exc}") from exc

    cols = {c.strip().lower(): c for c in raw.columns}
    date_col = _pick(cols, _DATE_COLS)
    amount_col = _pick(cols, _AMOUNT_COLS)
    if date_col is None or amount_col is None:
        raise DataError("CSV needs a date column and an amount column (e.g. 'date,amount,category').")
    cat_col = _pick(cols, _CATEGORY_COLS)
    desc_col = _pick(cols, _DESC_COLS)

    df = pd.DataFrame()
    df["date"] = pd.to_datetime(raw[date_col], errors="coerce", dayfirst=False)
    amt = raw[amount_col]
    if amt.dtype == object:
        amt = amt.astype(str).str.replace(r"[€£$,\s]", "", regex=True)
    df["amount"] = pd.to_numeric(amt, errors="coerce")
    if cat_col is not None:
        df["category"] = raw[cat_col].fillna("Other").astype(str).str.strip()
    elif desc_col is not None:
        df["category"] = [categorise(d, a) for d, a in zip(raw[desc_col], df["amount"].fillna(0))]
    else:
        df["category"] = np.where(df["amount"] > 0, INCOME, "Other")

    df = df.dropna(subset=["date", "amount"])
    if df.empty:
        raise DataError("No rows with a valid date and amount.")

    has_income = (df["category"].str.lower() == INCOME.lower()).any()
    if (df["amount"] >= 0).all() and not has_income:
        df["amount"] = -df["amount"]
    df.loc[df["category"].str.lower() == INCOME.lower(), "category"] = INCOME
    # Income rows should be positive even if the file stored them otherwise.
    inc = df["category"] == INCOME
    df.loc[inc, "amount"] = df.loc[inc, "amount"].abs()
    return df.sort_values("date").reset_index(drop=True)


def monthly_matrix(tx: pd.DataFrame) -> pd.DataFrame:
    """Month x category matrix of totals. Spending is reported as positive numbers."""
    tx = tx.copy()
    tx["month"] = tx["date"].dt.to_period("M")
    m = tx.pivot_table(index="month", columns="category", values="amount", aggfunc="sum", fill_value=0.0)
    full = pd.period_range(m.index.min(), m.index.max(), freq="M")
    m = m.reindex(full, fill_value=0.0)
    for c in m.columns:
        if c != INCOME:
            m[c] = -m[c]
    # Drop a trailing partial month: it would look like a spending collapse.
    last = tx["date"].max()
    if last.day < 25 and len(m) > 3:
        m = m.iloc[:-1]
    m.index.name = "month"
    return m


def sample_transactions(months: int = 30, seed: int = 7, start: str = "2024-06-01") -> pd.DataFrame:
    """Synthetic but plausible student budget in EUR (part-time job + term-time costs)."""
    rng = np.random.default_rng(seed)
    rows = []
    dates = pd.date_range(start, periods=months, freq="MS")
    for i, d in enumerate(dates):
        term = d.month not in (6, 7, 8)
        december = d.month == 12
        wage = rng.normal(1650 if not term else 1180, 90) * (1.25 if december else 1.0)
        rows.append((d + pd.Timedelta(days=24), round(wage, 2), INCOME))
        if term:
            rows.append((d, -650.0 - i * 2.5, "Rent"))
        for _ in range(4):
            rows.append((d + pd.Timedelta(days=int(rng.integers(0, 27))), -round(rng.gamma(9, 7.5), 2), "Groceries"))
        rows.append((d + pd.Timedelta(days=3), -round((96 if term else 55) + rng.normal(0, 8), 2), "Transport"))
        n_out = int(rng.poisson(9 if december else 6))
        for _ in range(n_out):
            rows.append((d + pd.Timedelta(days=int(rng.integers(0, 27))), -round(rng.gamma(3, 6.5), 2), "Eating out"))
        rows.append((d + pd.Timedelta(days=1), -(34.97 if i > 12 else 24.98), "Subscriptions"))
        rows.append((d + pd.Timedelta(days=10), -round(rng.gamma(2, 40) * (2.2 if december else 1), 2), "Shopping"))
    df = pd.DataFrame(rows, columns=["date", "amount", "category"])
    return df.sort_values("date").reset_index(drop=True)
