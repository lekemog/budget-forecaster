# Budget Forecaster

Python cash-flow forecasting app that estimates future balances, the probability of going overdrawn and the chance of hitting a savings goal. It selects a forecasting model for each transaction category using walk-forward validation and runs 5,000 simulations by default.

**Explore the project** · [Dashboard screenshot](docs/screenshot.png) · [Forecasting models](forecaster/models.py) · [Monte Carlo engine](forecaster/scenarios.py) · [Sample transactions](data/sample_transactions.csv)

Built by [Leke Mogaji](https://github.com/lekemog), [Alpha Matuluko](https://github.com/matulukoalpha) and Ambrose.

## Run the demo

```bash
git clone https://github.com/lekemog/budget-forecaster.git
cd budget-forecaster
python -m pip install -r requirements.txt
python -m uvicorn forecaster.api:app --reload
```

Open [localhost:8000](http://localhost:8000) and start with the bundled synthetic transactions. Change the starting balance, add a one-off expense or set a savings goal to see how the forecast distribution changes. For your own CSV, include `date` and `amount` columns, with optional `category` or `description` columns.

## How it works

| Stage | Approach |
| --- | --- |
| Data preparation | Parse bank CSV exports, categorise transactions and aggregate them monthly. |
| Forecasting | Compare moving averages, damped Holt trends, seasonal naive forecasts and additive damped Holt-Winters models. |
| Model selection | Choose the model with the lowest walk-forward, one-step mean absolute error (MAE) for each category. |
| Risk modelling | Jointly bootstrap historical forecast residuals across spending categories. |
| Scenario analysis | Apply changes to income, inflation, spending categories and one-off expenses. |

### Why we use simulation

A single forecast does not tell us much about the risk of running out of money. We use Monte Carlo simulation to generate a distribution of possible balances instead.

We resample an entire historical month's forecast errors together rather than drawing an independent error for every category. This helps preserve relationships between expenses that tend to move together, such as shopping and eating out around Christmas.

The dashboard displays the 5th, 25th, 50th, 75th and 95th percentiles, alongside the probability of going overdrawn and reaching a specified savings goal.

### Command line

```bash
python -m forecaster data/sample_transactions.csv --balance 800 --goal 1500 --inflation 2
```

### Docker

```bash
docker build -t budget-forecaster .
docker run -p 8000:8000 budget-forecaster
```

## API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | `/api/analyse` | Run forecasts and simulations with user-defined assumptions. |
| GET | `/api/sample.csv` | Download the synthetic sample dataset. |

The analysis endpoint accepts `csv`, `horizon`, `starting_balance`, `income_change_pct`, `inflation_pct`, `category_changes`, `one_offs`, `savings_goal` and `n_sims`. Interactive API documentation is available at `/docs`.

## Repository structure

```text
forecaster/
  data.py        Data ingestion and categorisation
  models.py      Forecasting and walk-forward validation
  scenarios.py   Monte Carlo simulation
  api.py         FastAPI backend
web/             Dashboard (JavaScript and Chart.js)
tests/           Automated tests
```

Install the test dependency with `python -m pip install -r requirements-dev.txt`, then run `python -m pytest -q`.

## Limitations and next steps

The current simulation samples errors independently across months, so it does not explicitly model persistent shocks such as several months of unemployment. Short histories (fewer than eight months) fall back to a six-month average, and seasonal models require at least 13 months of data.

We would like to explore persistent income shocks, more robust transaction categorisation and comparisons against longer out-of-sample histories.

The sample dataset is synthetic. Please do not commit personal bank transactions to this public repository.
