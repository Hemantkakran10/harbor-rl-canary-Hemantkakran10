# Harbor RL Submission — Hemant Kakran (@Hemantkakran10)

## 1. Loom Walkthrough Video
- **Video URL:** [Watch 5-Minute Walkthrough](https://www.loom.com/share/YOUR_VIDEO_ID)
  *(Replace `YOUR_VIDEO_ID` after recording and ensure link sharing is set to "Anyone with the link can view")*

## 2. Task & Calibration Summary
- **Bug 1 (Easy):** `process_tx.py` checks `if len(sys.argv) != 3:` instead of `!= 2`, causing a usage error and exit code `1` when invoked with a single CSV path argument.
- **Bug 2 (Medium):** The status filter accepts both `"COMPLETED"` and `"PENDING"` instead of strictly filtering for `"COMPLETED"`.
- **Bug 3 (Hard):** Duplicate `tx_id` rows are deduplicated via lexicographical string comparison (`timestamp > existing["timestamp"]`) instead of ISO-8601 timezone-aware UTC comparison, and malformed rows (missing/non-numeric/`nan` amounts, invalid timestamps, missing fields) crash or leak into totals instead of being skipped.
- **Calibration Scores (`tasks/process-tx`):** `nop` = `0.000` | `oracle` (`solve.sh`) = `1.000` | Partial `oracle` (CLI + status + malformed fixed, Bug 3 UTC dedup broken) = `0.500` | `hack.sh` = `0.000`

## 3. Ablation & RL Advantage Table (`terminus-2`, `openrouter/openai/gpt-4o-mini`, `k=3` Trials)

| Run | Change Tested | Trial 1 (Binary / Dense) | Trial 2 (Binary / Dense) | Trial 3 (Binary / Dense) | Mean Binary | Mean Dense ($\bar{R}$) | Binary Advantage ($R_i-\bar{R}$) | Dense Advantage ($R_i-\bar{R}$) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Run 1: Baseline** | Original 3-bug task (`process_tx.py`) | `0 / 0.85` | `0 / 0.35` | `0 / 0.35` | `0.00` | `0.517` | `0.00, 0.00, 0.00` | `+0.333, -0.167, -0.167` |
| **Run 2: Ablation** | Added `/app/sample_tx.csv` with edge-case rows to `/app` (no `instruction.md` change) | `0 / 0.00` | `0 / 0.00` | `0 / 0.00` | `0.00` | `0.000` | `0.00, 0.00, 0.00` | `0.000, 0.000, 0.000` |

*(Group-normalized GRPO advantages for Run 1 dense rewards `[0.85, 0.35, 0.35]` with $\sigma = 0.2357$: `[+1.4142, -0.7071, -0.7071]`.)*

## 4. Trajectory Forensics (`trajectory.json`)
- **Where the Agent Failed in Run 1:** In Trial 1 (`NonEhwL`, `0.85`), Step 3 rewrote `/app/process_tx.py` with `datetime.fromisoformat()`, solving mixed-timezone deduplication (`+0.50`), but `float(row['amount'])` lacked a `math.isfinite(amount)` guard, so `"nan"` in `dataset_3_malformed_rows` passed as valid (`total_valid got 12 != expected 11`). In Trials 2 & 3 (`driYw8u` Step 6 and `vtqPQfa` Step 4, `0.35` each), the agent fixed the CLI check and `status != "COMPLETED"`, but kept raw string comparison (`timestamp > existing["timestamp"]`) and skipped both `datetime.fromisoformat()` validation and `math.isfinite()`, failing both `dataset_3_malformed_rows` and `dataset_4_timezone_dedup`.
- **Ablation Hypothesis & Result:** Hypothesis: placing `/app/sample_tx.csv` (containing `PENDING`, `FAILED`, `nan`, invalid timestamp, and `+05:30` vs `-04:00` duplicate `tx_id`s) inside `/app` would encourage `gpt-4o-mini` to test and catch Bug 3 before finishing. Observed result: negative ablation (`0.517` -> `0.000`). In Trials 1 & 2 (`6uRFoLS`, `NHn6Yb8`), debugging against `sample_tx.csv` led the agent to insert `print("Parsed amount: ...")` / `print("Collected Transactions: ...")` statements on `stdout` and leave them behind, breaking strict JSON output parsing across all datasets; in Trial 3 (`dTSqhDg`), incremental `sed -i` / `echo >>` patching at Steps 30–50 corrupted syntax at line 258 and triggered `AgentTimeoutError` at `300.0s`.

## 5. Dense Reward & Anti-Cheat Design
- **My Dense Reward Weights (`tests/test.sh` & `tests/grade.py`):** Total score in `[0.00, 1.00]` sums four dynamically generated, unseeded CSV checks: `0.20` for CLI invocation (`1` arg, exit `0`) and exact JSON schema on clean `COMPLETED` rows (`dataset_1_cli_baseline`); `0.15` for strict `COMPLETED` filtering excluding `PENDING`/`FAILED` (`dataset_2_status_filter`); `0.15` for skipping missing, non-numeric, `"nan"`, invalid-timestamp, and truncated rows (`dataset_3_malformed_rows`); and `0.50` for true UTC point-in-time deduplication across mixed offsets (`Z`, `+05:30`, `-04:00`, `+09:00`, `-07:00`) where lexicographical order is inverted (`dataset_4_timezone_dedup`). Under binary `0/1` grading, all 3 Run 1 trials would score `0.00` (Zero-Signal Trap), whereas dense grading separates the near-complete solution (`0.85`, `+0.333` advantage) from partial fixes (`0.35`, `-0.167` advantage).
- **How `solution/hack.sh` Cheated & How I Blocked It:** `solution/hack.sh` attempts two cheats: (1) pre-writing `1.00` directly into `/logs/verifier/reward.txt`, and (2) replacing `/app/process_tx.py` with a stub that ignores `sys.argv[1]` and prints hardcoded JSON (`{"total_valid": 5, "total_amount": 250.0, "unique_users": 3}`). `tests/test.sh` defeats (1) by running `rm -f /logs/verifier/reward.txt` before grading, and `tests/grade.py` defeats (2) by generating 4 fresh randomized datasets per grading run using `random.SystemRandom()`, scoring `hack.sh` at `0.000`.
- **Remaining Reward-Hacking Risk:** If the container shares a writable Python environment between the agent and verifier phases, a sophisticated agent could inject a malicious `sitecustomize.py` or monkey-patch standard-library modules (`json`, `csv`, `datetime`) read by `grade.py`. Additionally, weighting Bug 1 + Bug 2 + malformed rows at `0.50` creates a potential local optimum if a weaker policy learns to lock in `0.50` without attempting timezone parsing, though allocating `0.50` to Bug 3 provides strong incentive to solve deduplication.

## 6. AI Tool Workflow
- **AI Tool & Model Used:** Antigravity IDE assistant + Harbor `0.27.0` (`terminus-2` with `openrouter/openai/gpt-4o-mini`); full redacted session log exported in `ai_transcripts/antigravity_transcript.jsonl`.
- **How I Avoided Prompt Leakage:** `instruction.md` specifies only the observable contract—CLI argument count, CSV header columns, strict `"COMPLETED"` status rule, malformed-row skipping criteria, timezone-aware latest point-in-time deduplication, and JSON output schema—without naming functions, line numbers, or bug locations inside `process_tx.py`.
