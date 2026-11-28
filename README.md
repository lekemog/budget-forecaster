# budget-forecaster

Python financial forecasting and scenario analysis for personal budgets.

Upload a bank export (or use the bundled sample), and the app forecasts every spending category and your income separately, then runs 5,000 Monte Carlo simulations to answer the questions that matter: *how much will I have in 12 months, how likely am I to go overdrawn, and how likely am I to hit my savings goal?*

![Budget Forecaster screenshot](docs/screenshot.png)

## Project authors

This project is a joint collaboration by:

- **Leke Mogaji** ([@lekemog](https://github.com/lekemog))
- **Alpha Matuluko** ([@matulukoalpha](https://github.com/matulukoalpha))

Both are credited as co-developers of the project.

## What it does

- **Reads messy CSVs.** Accepts `date` + `amount` (+ optional `category` or `description`). Bank exports without categories are auto-categorised by merchant keywords (Tesco, Leap, Deliveroo, Spotify, …).
- **Picks a model per category by backtest.** Each series is fitted with up to four candidates: 6-month average, damped-trend Holt, seasonal naive and Holt-Winters (additive, damped). The winner is chosen by **walk-forward one-step MAE**, not in-sample fit, so the model that actually predicted best out of sample wins.
- **Simulates realistic uncertainty.** Forecast errors from the backtest are **jointly bootstrapped** (one historical month of errors for every category at once), so categories that move together, like eating out and shopping in December, still move together in the simulation.
- **Scenario analysis.** Income shocks, annual inflation on spending, per-category cuts or increases, and dated one-off costs.
- **Outputs.** Percentile fan chart of your balance (5/25/50/75/95), probability of going overdrawn, probability of reaching a savings goal, and per-category model diagnostics.

## Run it

```bash
pip install -r requirements.txt
uvicorn forecaster.api:app --reload
# open http://localhost:8000
```

Command line:

```bash
python -m forecaster data/sample_transactions.csv --balance 800 --goal 1500 --inflation 2
```

Docker: `docker build -t budget-forecaster . && docker run -p 8000:8000 budget-forecaster`

## API

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/analyse` | Body: `csv` (raw text, optional), `horizon`, `starting_balance`, `income_change_pct`, `inflation_pct`, `category_changes`, `one_offs`, `savings_goal`, `n_sims` |
| `GET` | `/api/sample.csv` | Synthetic sample dataset |

Interactive docs at `/docs`.

## Project layout

```
forecaster/
  data.py        CSV parsing, auto-categorisation, monthly aggregation, sample data
  models.py      candidate models + walk-forward model selection
  scenarios.py   Monte Carlo engine (joint residual bootstrap)
  api.py         FastAPI app, serves the frontend
web/             frontend (vanilla JS + Chart.js)
tests/           pytest suite (run: pytest -q)
```

## Design notes and limitations

- Noise is drawn independently month to month, so the simulation doesn't model persistent shocks (e.g. losing a job for six months). Use the income-change slider for that.
- Short histories (< 8 months) fall back to a 6-month average; seasonality needs 13+ months.
- The sample data is synthetic and for demonstration only.
