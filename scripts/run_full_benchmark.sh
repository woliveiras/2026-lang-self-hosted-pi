#!/usr/bin/env bash
# Full re-collection: every language + every endpoint, single session.
#
# Use this when you want a CLEAN, self-contained dataset for the paper
# (no merging across heterogeneous runs/firmware/governors).
#
# Output:
#   data/benchmarks_<UTC-timestamp>.csv  (chosen by benchmark.py itself)
#   data/bench-server-logs/run_full_<localtime>.log
#
# Usage (on the Pi):
#   cd ~/2026-lang-self-hosted-pi
#   bash scripts/run_full_benchmark.sh

set -euo pipefail

cd "$(dirname "$0")/.."

TS="$(date +%Y%m%d_%H%M%S)"
LOG_DIR="data/bench-server-logs"
LOG="${LOG_DIR}/run_full_${TS}.log"
mkdir -p "$LOG_DIR"

# Mirror stdout/stderr to log
exec > >(tee -a "$LOG") 2>&1

echo "=== Full re-collection started: $(date -Is) ==="
echo "Log: $LOG"
echo

# Sanity checks (binaries are validated again by benchmark.py itself)
command -v wrk >/dev/null || { echo "ERROR: wrk not found"; exit 1; }

# Performance governor (best-effort)
for c in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
    echo performance | sudo tee "$c" >/dev/null || true
done

echo "=== Pre-run state ==="
cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null || true
vcgencmd measure_temp 2>/dev/null || true
uname -a
echo

# All five primary languages + python-1w appendix variant.
# benchmark.py picks a timestamped output path automatically when --output omitted.
python3 benchmark/benchmark.py \
    --languages go,rust,python,python-1w,nodejs,dotnet \
    --endpoints get_list,get_one,post,put,delete \
    --runs 30 \
    --warmup 3

echo
echo "=== Done: $(date -Is) ==="
echo "Log: $LOG"
ls -lh data/benchmarks_*.csv | tail -5
