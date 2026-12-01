#!/usr/bin/env bash
set -euo pipefail

mkdir -p /logs/verifier
rm -f /logs/verifier/reward.txt

SCORE=$(python3 /tests/grade.py)
printf "%.2f\n" "$SCORE" > /logs/verifier/reward.txt
