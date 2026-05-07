# Plan: 0009 — Benchmark Harness

## Approach

Implement `benchmark/benchmark.py` as a standalone Python 3 orchestrator that:
- Starts each server binary, waits for readiness, runs `wrk`, polls metrics, writes CSV
- Works on Linux (Raspberry Pi 5) with `/proc` filesystem access
- Has graceful macOS fallbacks for local development/CI testing

Implement `benchmark/wrk_post.lua` as the wrk Lua script for POST /items.

## Files to create

| File | Purpose |
|---|---|
| `benchmark/wrk_post.lua` | wrk Lua script that sends POST /items body |
| `benchmark/benchmark.py` | Main benchmark orchestrator |

## Design decisions

### Server commands
| Language | Command | Notes |
|---|---|---|
| go | `servers/go/server` | Compiled binary |
| rust | `servers/rust/target/release/server` | Compiled binary |
| python | `granian --interface asgi main:app --host 0.0.0.0 --port PORT` | Run from `servers/python/` with venv |
| nodejs | `node servers/nodejs/server.js` | ESM module |
| dotnet | `servers/dotnet/publish/Server` | AOT binary |

### Metric collection (Linux)
- **RAM**: Poll `/proc/<pid>/status` for VmRSS every 100ms
- **CPU**: Poll `/proc/<pid>/stat` + `/proc/stat` every 100ms
- **macOS fallback**: Use `ps -o rss= -p PID` and `ps -o %cpu= -p PID`

### System info
- `cpu_governor`: `/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor`
- `swap_mb`: `/proc/meminfo` SwapFree vs SwapTotal difference
- `pi_model`: `/proc/device-tree/model`
- `kernel_version`: `uname -r`

### wrk output parsing
- Use `-L` for latency histogram output
- Parse `Requests/sec` for RPS
- Parse percentile table for p50, p75, p90, p99
- Parse `Non-2xx` or `Socket errors` for error count

### Robustness
- Each run appended to CSV immediately (partial results recoverable)
- SIGTERM then SIGKILL if server doesn't stop in 5s
- Harness exits non-zero if server binary missing or fails to start
