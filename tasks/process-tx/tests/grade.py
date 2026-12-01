#!/usr/bin/env python3
"""Dynamic anti-cheat grader for /app/process_tx.py."""

import csv
import json
import os
import random
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

OFFSETS = [
    ("Z", timezone.utc),
    ("+00:00", timezone.utc),
    ("+05:30", timezone(timedelta(hours=5, minutes=30))),
    ("-04:00", timezone(timedelta(hours=-4))),
    ("+09:00", timezone(timedelta(hours=9))),
    ("-07:00", timezone(timedelta(hours=-7))),
]

HEADER = ["tx_id", "user_id", "amount", "status", "timestamp"]


def _format_dt(dt_utc: datetime, tz_label: str, tz_obj: timezone) -> str:
    local_dt = dt_utc.astimezone(tz_obj)
    if tz_label == "Z":
        return local_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return local_dt.isoformat()


def _rand_amount(rng: random.Random) -> float:
    return round(rng.uniform(5.0, 500.0), 2)


def _rand_utc(rng: random.Random) -> datetime:
    base = datetime(2025, 6, 15, 10, 0, 0, tzinfo=timezone.utc)
    return base + timedelta(
        days=rng.randint(0, 20),
        hours=rng.randint(0, 12),
        minutes=rng.randint(0, 59),
        seconds=rng.randint(0, 59),
    )


def _compute_expected(rows: list[list[str]]) -> dict:
    """Reference ground-truth computation over generated CSV rows."""
    latest = {}
    for row in rows:
        if len(row) < 5:
            continue
        tx_id, user_id, amount_raw, status, ts_raw = [c.strip() for c in row[:5]]
        if status != "COMPLETED":
            continue
        if not tx_id or not user_id or not amount_raw or not ts_raw:
            continue
        try:
            amount = float(amount_raw)
            if not (amount == amount and abs(amount) != float("inf")):
                continue
            dt = datetime.fromisoformat(ts_raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            dt_utc = dt.astimezone(timezone.utc)
        except ValueError:
            continue

        prev = latest.get(tx_id)
        if prev is None or dt_utc > prev["dt_utc"]:
            latest[tx_id] = {"user_id": user_id, "amount": amount, "dt_utc": dt_utc}

    return {
        "total_valid": len(latest),
        "total_amount": round(sum(v["amount"] for v in latest.values()), 2),
        "unique_users": len({v["user_id"] for v in latest.values()}),
    }


def _gen_dataset_1_baseline(rng: random.Random) -> list[list[str]]:
    """Clean COMPLETED transactions with unique tx_ids and Z timestamps."""
    count = rng.randint(8, 18)
    rows = []
    for i in range(count):
        tx_id = f"tx_base_{i}_{rng.randint(1000, 9999)}"
        user_id = f"user_{rng.randint(1, 7)}"
        amount = f"{_rand_amount(rng):.2f}"
        ts = _format_dt(_rand_utc(rng), "Z", timezone.utc)
        rows.append([tx_id, user_id, amount, "COMPLETED", ts])
    rng.shuffle(rows)
    return rows


def _gen_dataset_2_status_filter(rng: random.Random) -> list[list[str]]:
    """Unique tx_ids mixing COMPLETED, PENDING, and FAILED statuses."""
    rows = []
    statuses = (
        ["COMPLETED"] * rng.randint(8, 14)
        + ["PENDING"] * rng.randint(4, 8)
        + ["FAILED"] * rng.randint(4, 8)
    )
    for i, status in enumerate(statuses):
        tx_id = f"tx_stat_{i}_{rng.randint(1000, 9999)}"
        user_id = f"user_{rng.randint(1, 8)}"
        amount = f"{_rand_amount(rng):.2f}"
        ts = _format_dt(_rand_utc(rng), "Z", timezone.utc)
        rows.append([tx_id, user_id, amount, status, ts])
    rng.shuffle(rows)
    return rows


def _gen_dataset_3_malformed(rng: random.Random) -> list[list[str]]:
    """Mix of valid, PENDING/FAILED, and malformed rows."""
    rows = _gen_dataset_2_status_filter(rng)
    malformed = [
        [f"tx_bad_1_{rng.randint(100, 999)}", "user_9", "", "COMPLETED", "2025-06-15T12:00:00Z"],
        [f"tx_bad_2_{rng.randint(100, 999)}", "user_9", "not_a_number", "COMPLETED", "2025-06-15T12:05:00Z"],
        [f"tx_bad_3_{rng.randint(100, 999)}", "user_9", "nan", "COMPLETED", "2025-06-15T12:06:00Z"],
        [f"tx_bad_4_{rng.randint(100, 999)}", "user_9", "42.50", "COMPLETED", "invalid-timestamp"],
        [f"tx_bad_5_{rng.randint(100, 999)}", "user_9", "19.99", "COMPLETED", ""],
        ["", "user_9", "25.00", "COMPLETED", "2025-06-15T12:10:00Z"],
        [f"tx_bad_6_{rng.randint(100, 999)}", "", "30.00", "COMPLETED", "2025-06-15T12:15:00Z"],
        [f"tx_bad_7_{rng.randint(100, 999)}", "user_9", "15.00"],
    ]
    rows.extend(malformed)
    rng.shuffle(rows)
    return rows


def _gen_dataset_4_timezone_dedup(rng: random.Random) -> list[list[str]]:
    """Duplicate tx_ids across mixed offsets where string order != UTC order."""
    rows = []
    num_groups = rng.randint(6, 10)
    for i in range(num_groups):
        tx_id = f"tx_dup_{i}_{rng.randint(1000, 9999)}"
        t_early_utc = datetime(2025, 6, 15, 11, rng.randint(0, 59), rng.randint(0, 59), tzinfo=timezone.utc)
        t_late_utc = t_early_utc + timedelta(hours=rng.randint(2, 4), minutes=rng.randint(1, 30))

        # Format earlier UTC instant with positive offset (+05:30 or +09:00)
        pos_label, pos_tz = rng.choice([OFFSETS[2], OFFSETS[4]])
        # Format later UTC instant with negative offset (-04:00 or -07:00) or Z
        neg_label, neg_tz = rng.choice([OFFSETS[3], OFFSETS[5]])

        early_ts = _format_dt(t_early_utc, pos_label, pos_tz)
        late_ts = _format_dt(t_late_utc, neg_label, neg_tz)

        early_amt = f"{_rand_amount(rng):.2f}"
        late_amt = f"{(_rand_amount(rng) + 500.0):.2f}"
        early_user = f"user_early_{rng.randint(1, 5)}"
        late_user = f"user_late_{rng.randint(1, 5)}"

        rows.append([tx_id, early_user, early_amt, "COMPLETED", early_ts])
        rows.append([tx_id, late_user, late_amt, "COMPLETED", late_ts])

        if rng.random() < 0.5:
            mid_utc = t_early_utc + timedelta(minutes=30)
            mid_label, mid_tz = OFFSETS[0]
            rows.append([
                tx_id,
                f"user_mid_{rng.randint(1, 5)}",
                f"{_rand_amount(rng):.2f}",
                "COMPLETED",
                _format_dt(mid_utc, mid_label, mid_tz),
            ])

    # Add a few singletons across varied offsets
    for j in range(rng.randint(3, 6)):
        tx_id = f"tx_uniq_{j}_{rng.randint(1000, 9999)}"
        tz_label, tz_obj = rng.choice(OFFSETS)
        rows.append([
            tx_id,
            f"user_u_{rng.randint(1, 4)}",
            f"{_rand_amount(rng):.2f}",
            "COMPLETED",
            _format_dt(_rand_utc(rng), tz_label, tz_obj),
        ])

    rng.shuffle(rows)
    return rows


def _run_script(script_path: str, csv_path: str) -> tuple[bool, dict | None, str]:
    try:
        proc = subprocess.run(
            [sys.executable, script_path, csv_path],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.SubprocessError as exc:
        return False, None, f"execution error: {exc}"

    if proc.returncode != 0:
        return False, None, f"exit code {proc.returncode}; stderr={proc.stderr.strip()}"

    try:
        data = json.loads(proc.stdout.strip())
    except json.JSONDecodeError as exc:
        return False, None, f"invalid JSON: {exc}; stdout={proc.stdout.strip()}"

    if not isinstance(data, dict):
        return False, None, "JSON output is not an object"

    required = {"total_valid", "total_amount", "unique_users"}
    if set(data.keys()) != required:
        return False, None, f"unexpected keys: {set(data.keys())}"

    tv, ta, uu = data["total_valid"], data["total_amount"], data["unique_users"]
    if not isinstance(tv, int) or isinstance(tv, bool):
        return False, None, "total_valid must be an int"
    if not isinstance(uu, int) or isinstance(uu, bool):
        return False, None, "unique_users must be an int"
    if not isinstance(ta, (int, float)) or isinstance(ta, bool):
        return False, None, "total_amount must be numeric"

    return True, data, ""


def _matches_expected(got: dict, expected: dict) -> tuple[bool, str]:
    if got["total_valid"] != expected["total_valid"]:
        return False, f"total_valid got {got['total_valid']} != expected {expected['total_valid']}"
    if got["unique_users"] != expected["unique_users"]:
        return False, f"unique_users got {got['unique_users']} != expected {expected['unique_users']}"
    if abs(got["total_amount"] - expected["total_amount"]) > 1e-6:
        return False, f"total_amount got {got['total_amount']} != expected {expected['total_amount']}"
    if abs(got["total_amount"] - round(got["total_amount"], 2)) > 1e-9:
        return False, f"total_amount not rounded to 2 decimals: {got['total_amount']}"
    return True, ""


def grade(script_path: str) -> float:
    if not os.path.isfile(script_path):
        print(f"[grade] Missing target script: {script_path}", file=sys.stderr)
        return 0.0

    rng = random.SystemRandom()
    datasets = [
        ("dataset_1_cli_baseline", 0.20, _gen_dataset_1_baseline(rng)),
        ("dataset_2_status_filter", 0.15, _gen_dataset_2_status_filter(rng)),
        ("dataset_3_malformed_rows", 0.15, _gen_dataset_3_malformed(rng)),
        ("dataset_4_timezone_dedup", 0.50, _gen_dataset_4_timezone_dedup(rng)),
    ]

    total_score = 0.0
    with tempfile.TemporaryDirectory() as tmpdir:
        for name, weight, rows in datasets:
            csv_path = os.path.join(tmpdir, f"{name}.csv")
            with open(csv_path, mode="w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(HEADER)
                writer.writerows(rows)

            expected = _compute_expected(rows)
            ok, got, err = _run_script(script_path, csv_path)
            if not ok or got is None:
                print(f"[grade] FAIL {name} (weight {weight:.2f}): {err}", file=sys.stderr)
                continue

            matched, mismatch = _matches_expected(got, expected)
            if not matched:
                print(f"[grade] FAIL {name} (weight {weight:.2f}): {mismatch}", file=sys.stderr)
                continue

            print(f"[grade] PASS {name} (+{weight:.2f})", file=sys.stderr)
            total_score += weight

    return round(total_score, 2)


def main() -> None:
    target = sys.argv[1] if len(sys.argv) > 1 else "/app/process_tx.py"
    score = grade(target)
    print(f"{score:.2f}")


if __name__ == "__main__":
    main()
