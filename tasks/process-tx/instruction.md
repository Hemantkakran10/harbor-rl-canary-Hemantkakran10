Fix `/app/process_tx.py` so it reliably summarizes transaction CSV files from the command line.

### Requirements
1. **CLI Interface:**
   - The script must accept a single CSV file path as a command-line argument (`python3 /app/process_tx.py <csv_path>`), exit with status `0` on valid invocation, and print a single JSON object to stdout.
   - If the wrong number of arguments is supplied, print a usage message to stderr and exit with a non-zero status code.

2. **Input Schema & Filtering:**
   - Input CSV files have columns `tx_id,user_id,amount,status,timestamp`.
   - Include **only** transactions whose `status` is strictly `"COMPLETED"`. All other statuses (such as `"PENDING"` or `"FAILED"`) must be excluded.

3. **Malformed Row Handling:**
   - Gracefully skip malformed rows without crashing. A row is malformed if required fields (`tx_id`, `user_id`, `status`, `amount`, `timestamp`) are missing or empty, if `amount` cannot be parsed as a finite numeric value, or if `timestamp` is not a valid ISO-8601 timestamp.

4. **Point-in-Time Deduplication:**
   - Multiple valid rows may share the same `tx_id` across different ISO-8601 timezone offsets (for example, `Z`, `+05:30`, `-04:00`).
   - Deduplicate by `tx_id`, retaining only the row representing the latest actual point in time (compared in UTC / timezone-aware datetime order, not raw string order).

5. **Output Format:**
   - Output valid JSON to stdout with exactly these keys:
     - `"total_valid"`: integer count of deduplicated valid `COMPLETED` transactions
     - `"total_amount"`: float sum of their `amount` values, rounded to 2 decimal places
     - `"unique_users"`: integer count of distinct `user_id` values among those retained transactions
