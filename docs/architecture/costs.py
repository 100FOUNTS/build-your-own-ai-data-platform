"""Recompute monthly operating and first-year costs from reviewer inputs."""

import argparse
import json
from pathlib import Path


def estimate(data):
    results = {}
    for scenario, workload in data["scenarios"].items():
        results[scenario] = {}
        for choice, price in data["options"].items():
            operating = price["fixed_monthly_usd"] + workload["sites"] * price["per_site_monthly_usd"]
            operating += workload["lookups_per_month"] * price["per_lookup_usd"]
            results[scenario][choice] = {
                "monthly_usd": round(operating, 2),
                "first_year_usd": round(12 * operating + price["setup_usd"], 2),
            }
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(estimate(json.loads(args.inputs.read_text(encoding="utf-8"))), indent=2))


if __name__ == "__main__":
    main()
