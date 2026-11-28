"""Command line: python -m forecaster [transactions.csv] --horizon 12 --balance 500"""
import argparse
import json

from .data import load_transactions, monthly_matrix, sample_transactions
from .scenarios import Scenario, run


def main() -> None:
    p = argparse.ArgumentParser(description="Forecast a budget and run Monte Carlo scenarios.")
    p.add_argument("csv", nargs="?", help="Transactions CSV (date, amount, category). Omit for sample data.")
    p.add_argument("--horizon", type=int, default=12)
    p.add_argument("--balance", type=float, default=0.0, help="Starting balance")
    p.add_argument("--income-change", type=float, default=0.0, help="Income change in %%")
    p.add_argument("--inflation", type=float, default=0.0, help="Annual inflation on spending in %%")
    p.add_argument("--goal", type=float, default=None, help="Savings goal at end of horizon")
    p.add_argument("--json", action="store_true", help="Print full JSON result")
    a = p.parse_args()

    tx = load_transactions(open(a.csv).read()) if a.csv else sample_transactions()
    res = run(monthly_matrix(tx), a.horizon,
              Scenario(a.balance, a.income_change, a.inflation, savings_goal=a.goal))
    if a.json:
        print(json.dumps(res, indent=2))
        return
    print(f"{'Category':<16}{'Model':<24}{'Avg/mo (last 6)':>16}{'Avg/mo (fcst)':>15}{'MAE':>9}")
    for c in res["categories"]:
        print(f"{c['name']:<16}{c['model']:<24}{c['monthly_avg_last6']:>16.2f}{c['monthly_avg_forecast']:>15.2f}{c['mae']:>9.2f}")
    s = res["summary"]
    print(f"\nEnd balance after {a.horizon} months: median {s['expected_end_balance']:.2f} "
          f"(90% range {s['end_balance_p5']:.2f} to {s['end_balance_p95']:.2f})")
    print(f"Chance of going overdrawn: {s['prob_overdrawn']:.1%}")
    if s["prob_goal"] is not None:
        print(f"Chance of reaching goal {a.goal:.2f}: {s['prob_goal']:.1%}")


if __name__ == "__main__":
    main()
