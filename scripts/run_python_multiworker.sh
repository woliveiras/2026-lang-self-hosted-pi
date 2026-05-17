#!/usr/bin/env bash
# Run the Python session for the paper (Granian 4 workers + 1 worker appendix).
#
# Designed to be invoked on the Raspberry Pi 5 host (chinelo@192.168.1.158).
# Re-runs ONLY the python servers (multi-worker `python` and single-worker
# `python-1w`). All other languages (go, rust, nodejs, dotnet) keep their
# existing results from data/benchmarks_merged.csv.
#
# Output: data/benchmarks_python_multiworker.csv (separate file, easy to merge
# afterwards via analysis/analyze.py).
#
# Usage (on the Pi):
#   cd ~/2026-lang-self-hosted-pi
#   bash scripts/run_python_multiworker.sh

set -euo pipefail

cd "$(dirname "$0")/.."

TS="$(date +%Y%m%d_%H%M%S)"
OUT="data/benchmarks_python_multiworker_${TS}.csv"
LOG_DIR="data/bench-server-logs"
LOG="${LOG_DIR}/run_python_multiworker_${TS}.log"
mkdir -p "$LOG_DIR"

# Mirror all stdout/stderr to the log file
exec > >(tee -a "$LOG") 2>&1

echo "=== Run started: $(date -Is) ==="
echo "Output CSV: $OUT"
echo "Log file:   $LOG"
echo

# Sanity checks
command -v wrk >/dev/null || { echo "ERROR: wrk not found"; exit 1; }
[[ -x servers/python/.venv/bin/granian ]] || {
    echo "ERROR: granian venv missing. Run: make build-python"
    exit 1
}

# Performance governor (idempotent, requires sudo). Non-fatal if unavailable.
if command -v cpufreq-set >/dev/null 2>&1; then
    for c in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
        echo performance | sudo tee "$c" >/dev/null || true
    done
fi

# Confirm CPU governor + temperature before starting
echo "=== Pre-run state ==="
cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null || true
vcgencmd measure_temp 2>/dev/null || true
echo

# Both python variants in one session (so they share identical environment +
# shuffle ordering). Default: 3 warmup + 30 measured runs per (lang, endpoint).
python3 benchmark/benchmark.py \
    --languages python,python-1w \
    --endpoints get_list,get_one,post,put,delete \
    --runs 30 \
    --warmup 3 \
    --output "$OUT"

echo
echo "=== Done: $(date -Is) ==="
echo "Wrote CSV: $OUT"
echo "Wrote log: $LOG"
wc -l "$OUT"
