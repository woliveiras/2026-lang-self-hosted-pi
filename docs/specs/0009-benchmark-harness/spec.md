---
number: "0009"
slug: benchmark-harness
status: Implemented
created: 2026-05-07
updated: 2026-05-07
owner: "@woliveiras"
depends_on: ["0001", "0004", "0005", "0006", "0007", "0008"]
blocks: []
---

# 0009 — Benchmark Harness

## Context

The benchmark harness is the measurement engine of the study. It must orchestrate all
five servers according to the experimental protocol defined in the study design:
N=30 measured runs per server, 3 warmup runs discarded, randomized server order per
repetition, thermal cooldown between runs, and collection of all metrics (throughput,
latency, RAM, CPU, startup time, binary size).

Without a correct and reproducible harness, the collected data cannot support the
study's four research questions.

## Goal

Provide `benchmark/benchmark.py` — a Python orchestrator that starts each server binary,
waits for it to be ready, runs `wrk` with the Lua POST script, polls RSS memory via
`/proc/<pid>/status`, records all metrics, and writes a CSV to `data/benchmarks.csv`.

Also provide `benchmark/setup_db.py` (spec 0003) and `benchmark/wrk_post.lua` (the
wrk Lua payload script for `POST /items`).

## Non-goals

- Statistical analysis of the CSV (done in the research repo with R/pandas)
- Running the benchmark on any machine other than the Pi 5 (x86-64 numbers are not valid)
- Automatic re-run on thermal violation (manual intervention required)

## Functional requirements

| ID | Requirement |
|---|---|
| RF1 | Harness runs each server N=30 times per endpoint with 3 warmup runs discarded (configurable via `--runs`, `--warmup`, and `--endpoints` flags) |
| RF2 | Harness re-seeds the database (`setup_db.py`) before each measured run |
| RF3 | Server order within each repetition is randomized via a deterministic seeded shuffle (`--seed`, default 42) to prevent position bias while remaining reproducible |
| RF4 | Harness waits for a thermal cooldown between runs: CPU idle until core temp ≤ baseline + 5°C (bounded by a 5 min safety timeout) |
| RF5 | `wrk` is called with `-t4 -c30 -d30s -T30s -L` and one of the endpoint-specific Lua scripts: `wrk_post.lua`, `wrk_get_list.lua`, `wrk_get_one.lua`, `wrk_put.lua`, `wrk_delete.lua` |
| RF6 | RAM peak is measured as the maximum RSS from `/proc/<pid>/status` polled every 100 ms during the wrk window; RAM idle is sampled once after a 2 s settle window post-readiness, before traffic |
| RF7 | CPU usage is measured as the average across the wrk window via `/proc/<pid>/stat` |
| RF8 | Startup time is measured as wall-clock time from process launch to first successful `GET /` (or `GET /items`) response |
| RF9 | Binary size is recorded from `os.path.getsize()` before each run |
| RF10 | All metrics are appended to `data/benchmarks.csv` in the schema defined below |
| RF11 | Harness exits non-zero if any server fails to start within 10 seconds |
| RF12 | Harness kills the server process after each run (clean shutdown) |

## Contracts

### CSV schema (24 columns)

```
run_id, language, endpoint, run_number, is_warmup,
rps, p50_ms, p75_ms, p90_ms, p99_ms, errors,
ram_idle_mb, ram_peak_mb, cpu_avg_pct,
startup_s, binary_size_bytes,
rps_per_mb,
avg_power_w, energy_per_req_mj,
cpu_governor, swap_mb, pi_model, kernel_version,
timestamp_utc
```

| Column | Type | Description |
|---|---|---|
| `run_id` | UUID | Unique ID per run |
| `language` | string | `go`, `rust`, `python`, `nodejs`, `dotnet` |
| `endpoint` | string | `post`, `get_list`, `get_one`, `put`, `delete` |
| `run_number` | int | 1-based; warmup runs are ≤ `--warmup` |
| `is_warmup` | bool | `true` for warmup runs |
| `rps` | float | Requests per second from wrk |
| `p50_ms` … `p99_ms` | float | Latency percentiles from wrk |
| `errors` | int | Non-2xx/3xx responses + socket errors from wrk |
| `ram_idle_mb` | float | RSS sampled once after a 2s settle window post-readiness, before any benchmark traffic |
| `ram_peak_mb` | float | Peak RSS during wrk window (polled every 100ms) |
| `cpu_avg_pct` | float | Average CPU % during wrk window (aggregate of all cores; single-core saturation reads ~25% on 4-core Pi 5) |
| `startup_s` | float | Seconds from launch to first 2xx response (TCP+HTTP probe via socket, polled every 10ms) |
| `binary_size_bytes` | int | Binary file size (`os.path.getsize()`) |
| `rps_per_mb` | float | Derived: `rps / ram_peak_mb` |
| `avg_power_w` | float | Mean SoC power during wrk window via `vcgencmd pmic_read_adc` at 1Hz (0 if `--no-power` or vcgencmd unavailable) |
| `energy_per_req_mj` | float | `(avg_power_w × wrk_duration_s) / wrk_request_count × 1000` (both duration and request count read from wrk output) |
| `cpu_governor` | string | e.g., `performance` |
| `swap_mb` | int | Swap used at start of run (should be 0) |
| `pi_model` | string | From `/proc/device-tree/model` |
| `kernel_version` | string | From `uname -r` |
| `timestamp_utc` | ISO-8601 | Wall-clock start of run |

> Runs in which `wrk` fails (timeout, non-zero exit code, missing `Requests/sec` line) are **not** written to the CSV. Server stderr is captured to `$TMPDIR/bench-server-logs/<lang>-<ts>-<pid>.log` for post-hoc diagnosis.

### wrk Lua scripts

Five endpoint-specific Lua scripts are provided:

| Script | Method | URL | Body |
|---|---|---|---|
| `wrk_post.lua` | POST | `/items` | `{"name":"bench-item"}` |
| `wrk_get_list.lua` | GET | `/items` | none |
| `wrk_get_one.lua` | GET | `/items/:id` | none (cycles IDs 1–1000) |
| `wrk_put.lua` | PUT | `/items/:id` | `{"name":"bench-updated"}` (cycles IDs 1–1000) |
| `wrk_delete.lua` | DELETE | `/items/:id` | none (cycles IDs 1–1000; 404s expected after ~1000 deletes) |

### CLI interface

```
python3 benchmark/benchmark.py [OPTIONS]

Options:
  --runs INT       Number of measured runs per server per endpoint (default: 30)
  --warmup INT     Number of warmup runs to discard (default: 3)
  --port INT       Port servers listen on (default: 8080)
  --output PATH    Output CSV path (default: data/benchmarks.csv)
  --languages LIST Comma-separated subset to run (default: all five)
  --endpoints LIST Comma-separated endpoints to benchmark (default: all five)
```

### Server binary paths

| Language | Binary path |
|---|---|
| go | `servers/go/server` |
| rust | `servers/rust/target/release/server` |
| python | `servers/python/.venv/bin/uvicorn main:app --workers 1` |
| nodejs | `node servers/nodejs/server.js` |
| dotnet | `servers/dotnet/publish/Server` |

## Acceptance criteria

- [ ] AC1: Running `python3 benchmark/benchmark.py --runs 1 --warmup 0 --languages go` produces a CSV with exactly 1 row for Go
- [ ] AC2: CSV contains all 23 columns in the correct order
- [ ] AC3: `rps_per_mb` equals `rps / ram_peak_mb` for every row
- [ ] AC4: `is_warmup` is `false` for all rows when `--warmup 0` is used
- [ ] AC5: Harness exits non-zero and prints an error if a server binary is missing
- [ ] AC6: Harness exits non-zero if a server fails to respond within 10 seconds of start
- [ ] AC7: After a full run (`--runs 30 --warmup 3`), each language has exactly 30 rows with `is_warmup=false` and 3 with `is_warmup=true` (if warmup rows are kept in CSV)
- [ ] AC8: `cpu_governor` column is populated from `/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor`
- [ ] AC9: `swap_mb` is 0 for a correctly configured Pi (swap disabled before run)
- [ ] AC10: Harness kills the server process cleanly; no zombie processes remain after completion

## Risks

| Risk | Probability | Impact | Mitigation |
|---|---|---|---|
| Thermal throttling mid-run distorts results | Medium | High | RF4 enforces cooldown; `cpu_governor=performance` set before run; document Pi cooling setup in README |
| Pi reboots or crashes mid-run | Low | Medium | CSV is written append-per-run (not at end); partial results are recoverable |
| `wrk` not installed on Pi | Medium | High | Add `check-env` Makefile target (spec 0001 RF3) and document in README |
| Python polling at 100 ms misses a RAM spike | Low | Low | Peak RSS is a conservative measure; acceptable for the study's RQ1 |
| `/proc/<pid>/status` unavailable on non-Linux hosts | N/A | N/A | Harness is only run on the Pi; development on macOS uses dry-run mode |
