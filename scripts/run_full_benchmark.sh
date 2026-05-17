#!/usr/bin/env bash
# Full re-collection (May 2026 paper revision).
#
# Single self-contained dataset addressing reviewer-style concerns:
#   - N=50 measured runs per cell (was 30)
#   - Concurrency sweep on `get_one` (c=30, 60, 120, 240) for saturation analysis
#   - All 5 CRUD endpoints + new `mixed` endpoint (realistic workload)
#   - Python both at 4 workers (`python`) and 1 worker (`python-1w` appendix)
#   - Per-run memory time series (RSS/Pss/VmData) for offline heap analysis
#   - Optional cold-cache mode (`COLD_CACHE=1`) for startup_s sensitivity
#
# Run on the Pi (chinelo@192.168.1.158):
#   bash scripts/run_full_benchmark.sh
#
# Optional env toggles:
#   COLD_CACHE=1            enable --drop-caches (requires sudo NOPASSWD on tee)
#   RUNS=50                 override --runs
#   SWEEP="30,60,120,240"   override concurrency sweep list
#   SKIP_PHASE2=1           skip the concurrency sweep phase

set -euo pipefail

cd "$(dirname "$0")/.."

TS="$(date +%Y%m%d_%H%M%S)"
LOG_DIR="data/bench-server-logs"
LOG="${LOG_DIR}/run_full_${TS}.log"
mkdir -p "$LOG_DIR" data/heap-snapshots

exec > >(tee -a "$LOG") 2>&1

RUNS="${RUNS:-50}"
SWEEP="${SWEEP:-30,60,120,240}"
COLD_CACHE_FLAG=""
if [[ "${COLD_CACHE:-0}" == "1" ]]; then
    COLD_CACHE_FLAG="--drop-caches"
fi

echo "=== Full re-collection started: $(date -Is) ==="
echo "Log: $LOG"
echo "RUNS=$RUNS  SWEEP=$SWEEP  COLD_CACHE=${COLD_CACHE:-0}  SKIP_PHASE2=${SKIP_PHASE2:-0}"
echo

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

# -----------------------------------------------------------------------------
# Phase 1: main dataset (all 6 endpoints, c=30, all stacks + python-1w)
# -----------------------------------------------------------------------------
echo "=== Phase 1: main dataset (6 endpoints x 6 stacks x N=$RUNS @ c=30) ==="
python3 benchmark/benchmark.py \
    --languages go,rust,python,python-1w,nodejs,dotnet \
    --endpoints get_list,get_one,post,put,delete,mixed \
    --runs "$RUNS" \
    --warmup 3 \
    --connections 30 \
    --heap-snapshot \
    $COLD_CACHE_FLAG

# -----------------------------------------------------------------------------
# Phase 2: concurrency sweep on the dominant read endpoint (get_one)
# -----------------------------------------------------------------------------
if [[ "${SKIP_PHASE2:-0}" != "1" ]]; then
    echo
    echo "=== Phase 2: concurrency sweep get_one x ${SWEEP} (N=$RUNS) ==="
    python3 benchmark/benchmark.py \
        --languages go,rust,python,nodejs,dotnet \
        --endpoints get_one \
        --runs "$RUNS" \
        --warmup 3 \
        --connections-sweep "$SWEEP" \
        --heap-snapshot \
        $COLD_CACHE_FLAG
fi

echo
echo "=== Done: $(date -Is) ==="
echo "Log: $LOG"
ls -lh data/benchmarks_*.csv | tail -5
echo "Heap snapshots: $(ls data/heap-snapshots/ 2>/dev/null | wc -l) files"
