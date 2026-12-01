#!/usr/bin/env python3
"""Process a transaction CSV file and print a JSON summary to stdout."""

import csv
import json
import sys


def process_transactions(csv_path: str) -> dict:
    """Read transactions from csv_path and return summary metrics."""
    latest_by_tx = {}

    with open(csv_path, mode="r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            status = (row.get("status") or "").strip()
            if status not in ("COMPLETED", "PENDING"):
                continue

            tx_id = (row.get("tx_id") or "").strip()
            user_id = (row.get("user_id") or "").strip()
            amount = float(row["amount"])
            timestamp = row["timestamp"].strip()

            existing = latest_by_tx.get(tx_id)
            if existing is None or timestamp > existing["timestamp"]:
                latest_by_tx[tx_id] = {
                    "tx_id": tx_id,
                    "user_id": user_id,
                    "amount": amount,
                    "timestamp": timestamp,
                }

    total_valid = len(latest_by_tx)
    total_amount = round(sum(item["amount"] for item in latest_by_tx.values()), 2)
    unique_users = len({item["user_id"] for item in latest_by_tx.values()})

    return {
        "total_valid": total_valid,
        "total_amount": total_amount,
        "unique_users": unique_users,
    }


def main() -> None:
    if len(sys.argv) != 3:
        print("Usage: python3 process_tx.py <csv_path>", file=sys.stderr)
        sys.exit(1)

    csv_path = sys.argv[1]
    summary = process_transactions(csv_path)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
