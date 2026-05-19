#!/usr/bin/env bash
# run_on_pi.sh — Pi-side orchestrator for the full data collection.
#
# Architecture (two-machine setup, May 2026 paper revision):
#   - Pi  (this machine): runs the 5 servers + benchmark.py harness, which
#     measures CPU/RAM/power/temperature locally. Harness waits for `wrk`
#     output to be delivered by the Mac via SSH (--remote-wrk wait).
#   - Mac (load generator): runs wrk against the Pi over the LAN. See
#     run_on_mac.sh. wrk is intentionally off-Pi so the load generator
#     does not contaminate Pi CPU/RAM/power measurements.
#
# Prerequisites on the Pi:
#   - All 5 servers buildable (Go, Rust, Python, Node.js, .NET AOT).
#   - SSH key-based access FROM the Mac TO the Pi already configured (the
#     Mac script will SSH into the Pi to deliver wrk results).
#   - Performance governor will be set automatically (best-effort sudo).
#   - For COLD_CACHE=1, the user must have NOPASSWD sudo on `tee`.
#
# Usage (default = full revision dataset):
#   bash scripts/run_on_pi.sh
#
# Env toggles:
#   RUNS=50                    measured runs per cell (default 50)
#   SWEEP="30,60,120,240"      concurrency sweep levels for Phase 2
#   COLD_CACHE=1               drop page caches before each run
#   SKIP_PHASE1=1              skip main 6x6 dataset
#   SKIP_PHASE2=1              skip concurrency sweep on get_one
#   SKIP_PHASE3=1              skip heap-profile phase (official profilers)
#   LANGUAGES=...              override language list (Phase 1)
#   ENDPOINTS=...              override endpoint list (Phase 1)

set -euo pipefail

cd "$(dirname "$0")/.."

TS="$(date +%Y%m%d_%H%M%S)"
LOG_DIR="data/bench-server-logs"
LOG="${LOG_DIR}/run_on_pi_${TS}.log"
mkdir -p "$LOG_DIR" data/heap-snapshots data/heap-profiles

exec > >(tee -a "$LOG") 2>&1

RUNS="${RUNS:-50}"
SWEEP="${SWEEP:-30,60,120,240}"
LANGUAGES="${LANGUAGES:-go,rust,python,python-1w,nodejs,dotnet}"
ENDPOINTS="${ENDPOINTS:-get_list,get_one,post,put,delete,mixed}"

COLD_CACHE_FLAG=""
if [[ "${COLD_CACHE:-0}" == "1" ]]; then
    COLD_CACHE_FLAG="--drop-caches"
fi

echo "=== Pi-side collection started: $(date -Is) ==="
echo "Log: $LOG"
echo "RUNS=$RUNS  SWEEP=$SWEEP  COLD_CACHE=${COLD_CACHE:-0}"
echo "SKIP_PHASE1=${SKIP_PHASE1:-0}  SKIP_PHASE2=${SKIP_PHASE2:-0}  SKIP_PHASE3=${SKIP_PHASE3:-0}"
echo "LANGUAGES=$LANGUAGES"
echo "ENDPOINTS=$ENDPOINTS"
echo "Cooldown: target=${BENCH_COOLDOWN_TARGET_C:-65}°C delta=${BENCH_THERMAL_DELTA_C:-15}°C max_wait=${BENCH_COOLDOWN_MAX_S:-60}s"
echo

# Sanity: we do NOT need wrk on the Pi (the Mac runs it). Warn if user has
# wrk installed locally just so they don't think it will be used here.
if command -v wrk >/dev/null 2>&1; then
    echo "[note] wrk is installed on the Pi but will NOT be used here."
    echo "[note] The Mac (via run_on_mac.sh) must be running wrk_runner.py."
fi

# Make sure the Mac is connected. The Pi cannot verify it directly, so we
# just remind the operator. wrk_runner.py polls /tmp/bench_wrk_request.json
# every 1s; if the file sits there >2x duration the operator forgot the Mac.
echo "[info] Confirm that run_on_mac.sh is RUNNING on the Mac before continuing."
echo "[info] (The harness will hang on the first wrk request otherwise.)"
echo

# Performance governor (best-effort).
for c in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
    echo performance | sudo tee "$c" >/dev/null 2>&1 || true
done

echo "=== Pre-run state ==="
cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null || true
vcgencmd measure_temp 2>/dev/null || true
uname -a
echo "--- disk ---"
df -h / /tmp 2>/dev/null || true
echo

# Clean stale wrk protocol files and any legacy /tmp log dir from previous
# interrupted runs. Server logs now go to data/bench-server-logs/ (disk),
# but we still purge /tmp/bench-server-logs in case an old harness wrote there.
rm -f /tmp/bench_wrk_request.json /tmp/bench_wrk_result.txt
rm -rf /tmp/bench-server-logs 2>/dev/null || true

# -----------------------------------------------------------------------------
# Phase 1: main dataset (all endpoints x all stacks @ c=30, N=$RUNS)
# -----------------------------------------------------------------------------
if [[ "${SKIP_PHASE1:-0}" != "1" ]]; then
    echo "=== Phase 1: main dataset ==="
    python3 benchmark/benchmark.py \
        --languages "$LANGUAGES" \
        --endpoints "$ENDPOINTS" \
        --runs "$RUNS" \
        --warmup 3 \
        --connections 30 \
        --heap-snapshot \
        --remote-wrk wait \
        $COLD_CACHE_FLAG
fi

# -----------------------------------------------------------------------------
# Phase 2: concurrency sweep on get_one (saturation analysis)
# -----------------------------------------------------------------------------
if [[ "${SKIP_PHASE2:-0}" != "1" ]]; then
    echo
    echo "=== Phase 2: concurrency sweep get_one x ${SWEEP} ==="
    python3 benchmark/benchmark.py \
        --languages go,rust,python,nodejs,dotnet \
        --endpoints get_one \
        --runs "$RUNS" \
        --warmup 3 \
        --connections-sweep "$SWEEP" \
        --heap-snapshot \
        --remote-wrk wait \
        $COLD_CACHE_FLAG
fi

# -----------------------------------------------------------------------------
# Phase 3: heap profile dump per language (official profilers, not in CSV)
# -----------------------------------------------------------------------------
if [[ "${SKIP_PHASE3:-0}" != "1" ]]; then
    echo
    echo "=== Phase 3: heap profile (go pprof / tracemalloc / heapsnapshot / GC info / /proc) ==="
    python3 benchmark/benchmark.py \
        --languages go,rust,python,nodejs,dotnet \
        --endpoints mixed \
        --runs 1 \
        --warmup 0 \
        --connections 30 \
        --heap-profile-only \
        --remote-wrk wait
fi

echo
echo "=== Done: $(date -Is) ==="
echo "Log: $LOG"
echo "CSV files:"
ls -lh data/benchmarks_*.csv 2>/dev/null | tail -5 || true
echo "Heap snapshots: $(ls data/heap-snapshots/ 2>/dev/null | wc -l) files"
echo "Heap profiles:  $(ls data/heap-profiles/ 2>/dev/null | wc -l) files"
