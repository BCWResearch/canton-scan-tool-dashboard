#!/usr/bin/env bash
# Extract time-series data from PROD Scan API for dashboard v3
# Usage: bash extract_prod_timeseries.sh
# Prereq: kubectl port-forward svc/scan-app 3128:3128 (PROD)

set -euo pipefail

RESOLVE="scan.sv-1.global.canton.network.sync.global:3128:127.0.0.1"
BASE="https://scan.sv-1.global.canton.network.sync.global:3128/api/scan"
OUT="$(dirname "$0")/prod_timeseries"
mkdir -p "$OUT"

scan_get() {
  curl -sf --resolve "$RESOLVE" "$BASE/$1"
}

scan_post() {
  curl -sf --resolve "$RESOLVE" -X POST -H 'Content-Type: application/json' -d "$2" "$BASE/$1"
}

echo "=== Step 1: Get current round and round range ==="
LATEST=$(scan_get "v0/round-of-latest-data")
echo "$LATEST" | tee "$OUT/round_of_latest_data.json"

CURRENT_ROUND=$(echo "$LATEST" | python3 -c "import sys,json; print(json.load(sys.stdin)['round'])")
CURRENT_TS=$(echo "$LATEST" | python3 -c "import sys,json; print(json.load(sys.stdin)['effectiveAt'])")
echo "Current round: $CURRENT_ROUND at $CURRENT_TS"

AGG=$(scan_get "v0/aggregated-rounds")
echo "$AGG" | tee "$OUT/aggregated_rounds.json"
START_ROUND=$(echo "$AGG" | python3 -c "import sys,json; print(json.load(sys.stdin)['start'])")
echo "Start round: $START_ROUND"

echo ""
echo "=== Step 2: Find rounds at month boundaries ==="
# Sample round-totals to map round→timestamp, then find month boundaries
# We sample every ~2100 rounds (≈ half month) to build a round↔time mapping
echo "Building time mapping with batch requests (every 500th round)..."

python3 << PYEOF
import json, subprocess, sys, os

out_dir = "$OUT"
resolve = "$RESOLVE"
base = "$BASE"
start = $START_ROUND
end = $CURRENT_ROUND

mapping = {}
# Fetch in chunks of 500 rounds, sampling every 500th round
step = 500
positions = list(range(start, end + 1, step))
if end not in positions:
    positions.append(end)

for i, r in enumerate(positions):
    try:
        result = subprocess.run(
            ["curl", "-sf", "--resolve", resolve, "-X", "POST",
             "-H", "Content-Type: application/json",
             "-d", json.dumps({"start_round": r, "end_round": r}),
             f"{base}/v0/round-totals"],
            capture_output=True, text=True, timeout=30
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            for entry in data.get("entries", []):
                mapping[entry["closed_round"]] = entry["closed_round_effective_at"]
            if (i + 1) % 10 == 0:
                sys.stderr.write(f"  Progress: {i+1}/{len(positions)} rounds mapped\n")
    except Exception as e:
        sys.stderr.write(f"  Failed round {r}: {e}\n")

# Save mapping
with open(os.path.join(out_dir, "round_time_map.json"), "w") as f:
    json.dump(mapping, f, indent=2)

# Find rounds closest to month boundaries
from datetime import datetime
month_boundaries = {}
for r, ts in sorted(mapping.items(), key=lambda x: int(x[0])):
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    month_key = dt.strftime("%Y-%m")
    # Keep the LAST round of each month (cumulative data)
    month_boundaries[month_key] = int(r)

# Also store the first round of each month for delta calculations
first_of_month = {}
for r, ts in sorted(mapping.items(), key=lambda x: int(x[0])):
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    month_key = dt.strftime("%Y-%m")
    if month_key not in first_of_month:
        first_of_month[month_key] = int(r)

result = {
    "last_round_per_month": month_boundaries,
    "first_round_per_month": first_of_month,
    "total_rounds_mapped": len(mapping),
}
print(json.dumps(result, indent=2))

with open(os.path.join(out_dir, "month_rounds.json"), "w") as f:
    json.dump(result, f, indent=2)

sys.stderr.write(f"\nMonth boundaries found: {json.dumps(month_boundaries, indent=2)}\n")
PYEOF

echo ""
echo "=== Step 3: Fetch round-party-totals at each month boundary ==="
# This is the key data — cumulative per-validator stats at each month end

python3 << PYEOF
import json, subprocess, sys, os

out_dir = "$OUT"
resolve = "$RESOLVE"
base = "$BASE"

with open(os.path.join(out_dir, "month_rounds.json")) as f:
    months = json.load(f)

last_rounds = months["last_round_per_month"]

for month, rnd in sorted(last_rounds.items()):
    fname = os.path.join(out_dir, f"round_party_totals_{month}.json")
    if os.path.exists(fname) and os.path.getsize(fname) > 100:
        sys.stderr.write(f"  {month} (round {rnd}) — already exists, skipping\n")
        continue

    sys.stderr.write(f"  Fetching {month} (round {rnd})...")
    try:
        result = subprocess.run(
            ["curl", "-sf", "--resolve", resolve, "-X", "POST",
             "-H", "Content-Type: application/json",
             "-d", json.dumps({"start_round": rnd, "end_round": rnd}),
             f"{base}/v0/round-party-totals"],
            capture_output=True, text=True, timeout=120
        )
        if result.returncode == 0:
            with open(fname, "w") as f:
                f.write(result.stdout)
            size = len(result.stdout)
            sys.stderr.write(f" OK ({size} bytes)\n")
        else:
            sys.stderr.write(f" FAILED (exit {result.returncode})\n")
    except Exception as e:
        sys.stderr.write(f" ERROR: {e}\n")

sys.stderr.write("\nDone!\n")
PYEOF

echo ""
echo "=== Step 4: Fetch additional endpoints ==="

echo "Fetching top-validators-by-validator-faucets..."
scan_get "v0/top-validators-by-validator-faucets?round=$CURRENT_ROUND&limit=100" \
  > "$OUT/top_validators_by_faucets.json" && echo "OK" || echo "FAILED"

echo "Fetching rewards-collected..."
scan_get "v0/rewards-collected" \
  > "$OUT/rewards_collected.json" && echo "OK" || echo "FAILED"

echo "Fetching round-totals for last 30 days (~4300 rounds)..."
THIRTY_DAYS_AGO=$((CURRENT_ROUND - 4300))
scan_post "v0/round-totals" "{\"start_round\":$THIRTY_DAYS_AGO,\"end_round\":$CURRENT_ROUND}" \
  > "$OUT/round_totals_last_30d.json" && echo "OK" || echo "FAILED"

echo ""
echo "=== Done ==="
echo "Output files in: $OUT/"
ls -lh "$OUT/"
echo ""
echo "Total data collected:"
du -sh "$OUT/"
