#!/usr/bin/env bash
# run_on_mac.sh — Mac-side load generator companion.
#
# Architecture (two-machine setup):
#   - Mac (this machine): runs wrk against the Pi over the LAN. wrk_runner.py
#     polls the Pi via SSH for /tmp/bench_wrk_request.json, runs wrk against
#     http://PI_IP:PORT, and writes /tmp/bench_wrk_result.txt back via SSH.
#   - Pi: runs the harness + servers. See run_on_pi.sh.
#
# Why wrk runs here and not on the Pi:
#   wrk consumes ~1 CPU core and ~50MB RAM and would contaminate the Pi's
#   CPU/RAM/power measurements. Keeping it on the Mac isolates the System
#   Under Test cleanly.
#
# Prerequisites on the Mac:
#   - wrk installed:        brew install wrk
#   - SSH key-based access to the Pi without a password prompt, e.g.:
#       ssh-copy-id pi-user@pi-hostname.local
#       ssh pi-user@pi-hostname.local echo ok   # must print "ok" with no prompt
#   - This repo checked out (the script uses ./benchmark/*.lua and
#     ./benchmark/wrk_runner.py).
#
# Usage:
#   PI_HOST=pi-user@pi-hostname.local PI_IP=pi-hostname.local bash scripts/run_on_mac.sh
#
# Env toggles:
#   PI_HOST=pi-user@pi-hostname.local SSH target for the Pi
#   PI_IP=pi-hostname.local           IP or hostname the load generator uses for wrk

set -euo pipefail

cd "$(dirname "$0")/.."

: "${PI_HOST:?Set PI_HOST to the Pi SSH target, e.g. pi-user@pi-hostname.local}"
: "${PI_IP:?Set PI_IP to the Pi address used by wrk, e.g. pi-hostname.local or 192.168.1.23}"

LUA_DIR="$(pwd)/benchmark"

echo "=== Mac-side load generator ==="
echo "PI_HOST=$PI_HOST"
echo "PI_IP=$PI_IP"
echo "LUA_DIR=$LUA_DIR"
echo

command -v wrk >/dev/null || { echo "ERROR: wrk not found. Install with: brew install wrk"; exit 1; }
command -v python3 >/dev/null || { echo "ERROR: python3 not found"; exit 1; }

# Verify SSH non-interactively. wrk_runner.py also checks, but failing here
# gives a clearer error before the long-running session starts.
echo "[info] Verifying SSH to $PI_HOST (BatchMode, no password prompt)..."
if ! ssh -o BatchMode=yes -o ConnectTimeout=10 "$PI_HOST" echo ok >/dev/null 2>&1; then
    echo "ERROR: SSH to $PI_HOST failed without a password prompt." >&2
    echo "       Run:  ssh-copy-id $PI_HOST" >&2
    exit 1
fi
echo "[info] SSH OK."

# Verify wrk reachability to the Pi (best-effort).
echo "[info] Verifying TCP reachability to $PI_IP:8080 (will be tested by wrk anyway)..."
if ! nc -z -G 5 "$PI_IP" 8080 2>/dev/null; then
    echo "[note] Port 8080 on $PI_IP is not open YET — this is expected"
    echo "[note] before the Pi harness starts the first server. Continuing."
fi

# Pre-flight: warn if a stale request file is on the Pi from a prior crash.
if ssh -o BatchMode=yes "$PI_HOST" "test -f /tmp/bench_wrk_request.json" 2>/dev/null; then
    echo "[warn] Stale /tmp/bench_wrk_request.json on the Pi. Removing."
    ssh -o BatchMode=yes "$PI_HOST" "rm -f /tmp/bench_wrk_request.json /tmp/bench_wrk_result.txt" || true
fi

echo
echo "[info] Starting wrk_runner.py. Now run scripts/run_on_pi.sh on the Pi."
echo "[info] Press Ctrl-C here when the Pi prints '[done] Results written to ...'."
echo

exec python3 benchmark/wrk_runner.py \
    --pi "$PI_HOST" \
    --pi-ip "$PI_IP" \
    --lua-dir "$LUA_DIR"
