#!/usr/bin/env bash
set -euo pipefail

cat <<'EOF' > /app/process_tx.py
#!/usr/bin/env python3
"""Process a transaction CSV file and print a JSON summary to stdout."""

import csv
import json
import math
import sys
from datetime import datetime, timezone


def _parse_iso_utc(raw_ts: str) -> datetime:
    """Parse an ISO-8601 timestamp string into a UTC-aware datetime."""
    dt = datetime.fromisoformat(raw_ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def process_transactions(csv_path: str) -> dict:
    """Read transactions from csv_path and return summary metrics."""
    latest_by_tx = {}

    with open(csv_path, mode="r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            status = (row.get("status") or "").strip()
            if status != "COMPLETED":
                continue

            tx_id = (row.get("tx_id") or "").strip()
            user_id = (row.get("user_id") or "").strip()
            amount_raw = (row.get("amount") or "").strip()
            ts_raw = (row.get("timestamp") or "").strip()

            if not tx_id or not user_id or not amount_raw or not ts_raw:
                continue

            try:
                amount = float(amount_raw)
                if not math.isfinite(amount):
                    continue
                ts_utc = _parse_iso_utc(ts_raw)
            except (TypeError, ValueError):
                continue

            existing = latest_by_tx.get(tx_id)
            if existing is None or ts_utc > existing["ts_utc"]:
                latest_by_tx[tx_id] = {
                    "tx_id": tx_id,
                    "user_id": user_id,
                    "amount": amount,
                    "ts_utc": ts_utc,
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
    if len(sys.argv) != 2:
        print("Usage: python3 process_tx.py <csv_path>", file=sys.stderr)
        sys.exit(1)

    csv_path = sys.argv[1]
    summary = process_transactions(csv_path)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
EOF

chmod +x /app/process_tx.py
