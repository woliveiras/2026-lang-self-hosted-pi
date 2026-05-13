# 2026-lang-self-hosted-pi — Project Context

This document is the single source of context for anyone (human or agent) working in
this repository. Read it before touching any code.

---

## What this project is

This repository contains the **five HTTP server implementations** and the **benchmark
harness** of an empirical study comparing programming languages on resource-constrained
edge hardware.

The study compares Go, Rust, Python, Node.js, and .NET on a **Raspberry Pi 5 (8 GB RAM,
arm64)**, running a realistic workload: an HTTP server with CRUD operations on SQLite.
The goal is to answer, with measured data, which language offers the best balance
between performance and memory consumption in this context.

The full study (design, research questions, statistical protocol, related work) is
documented in the separate research repository:
`woliveiras/research`, file `papers/2026-lang-self-hosted-pi/study_design.md`.

---

## Research questions (summary)

| # | Question |
|---|---|
| RQ1 | Which language has the lowest RAM footprint at idle and under load? |
| RQ2 | Which language offers the best balance between throughput and RAM? (metric: `rps_per_mb = rps / ram_peak_mb`) |
| RQ3 | Which language has the shortest startup time and smallest binary size? |
| RQ4 | Which language consumes the least energy per request? |

The key study metric is **`rps_per_mb`**: requests per second divided by peak RAM in MB.
It operationalizes "best balance" in a measurable and falsifiable way.

---

## Declared hypotheses (pre-registration)

To avoid confirmation bias, hypotheses are declared before data collection:

- **H1 (Go)**: Go will have the best `rps_per_mb` by combining high performance with
  low memory usage and a concurrent low-latency GC (pauses typically below 1 ms).
- **H2 (Rust)**: Rust will have the lowest RAM footprint and highest raw throughput.
- **H3 (Python)**: Python will have the lowest throughput and highest RAM usage (lower bound).
- **H4 (.NET)**: .NET and Node.js will fall between Go/Rust and Python.

---

## Language and version matrix

All versions verified against official documentation on 2026-05-07.

| Language | Version | HTTP Framework | SQLite Driver |
|---|---|---|---|
| Go | **1.26.2** | `net/http` (stdlib) | `modernc.org/sqlite v1.50.0` (pure Go, no CGo) |
| Rust | **1.95.0** | Axum **0.8.9** | `sqlx` with `sqlite` feature + `runtime-tokio` |
| Python | **3.13** | FastAPI **0.136.1** + granian | `sqlite3` (builtin) |
| Node.js | **24 LTS** | Fastify **5.8.5** | `better-sqlite3` (sync, native addon) |
| .NET | **10.0 LTS** | ASP.NET Core Minimal APIs + Kestrel (Native AOT) | `Microsoft.Data.Sqlite` 9.x |

### Why these framework choices?

- **Go `net/http`**: no external framework — the stdlib is sufficient and eliminates
  performance variables introduced by frameworks.
- **Rust Axum**: the most widely adopted framework in the async Rust ecosystem in 2026; built on Tokio.
- **Python FastAPI + granian**: FastAPI is the highest-performance Python framework in the
  mature ecosystem. `granian` replaces `uvicorn` as the ASGI server — it is implemented in Rust,
  2-3x faster than uvicorn, and is a drop-in replacement without any application code changes.
  It is the growing community recommendation for FastAPI in 2026.
- **Node.js Fastify**: ~2-3x faster than Express in benchmarks; represents the
  current best practice for Node.js HTTP.
- **.NET Minimal APIs + Native AOT**: lower overhead than MVC; Kestrel is one of the fastest HTTP
  servers in the .NET ecosystem. `PublishAot=true` is a native .NET 10 feature that eliminates
  the JIT at runtime, reducing startup time, RAM, and binary size — ideal for resource-constrained hardware.

### Why `modernc.org/sqlite` instead of `mattn/go-sqlite3`?

`mattn/go-sqlite3` requires CGo, which complicates cross-compilation to `linux/arm64`
from macOS. `modernc.org/sqlite` is a pure-Go port of SQLite, no CGo, that cross-compiles
trivially with `CGO_ENABLED=0 GOARCH=arm64 GOOS=linux`.

### Why .NET 10 instead of .NET 8?

.NET 10 is the most recent LTS (released November 2025). .NET 8 is still supported
until November 2026, but a study published in 2026 should use the current LTS.

### Technologies considered and rejected

The alternatives below were explicitly evaluated before starting implementation.
Documenting the rejection avoids rework and ensures reproducibility.

| Language | Alternative | Decision | Rationale |
|---|---|---|---|
| Go | Fiber (fasthttp) | Rejected | 2-3x faster than `net/http` in HTTP-bound benchmarks, but changes the unit of comparison from "language runtime" to "framework choice". The Go hypothesis is about the runtime, not a niche framework. |
| Rust | actix-web | Rejected | Historically leads TechEmpower rankings in Rust. Rejected because (1) Axum is the current community standard and (2) the workload is SQLite-bound — the bottleneck is disk, not the HTTP layer, making the difference between frameworks marginal. |
| Python | uvicorn | Replaced by granian | Original choice. Replaced because granian is now the FastAPI community recommendation: implemented in Rust, 2-3x faster under load, drop-in replacement without any application code changes. |
| Node.js | hyper-express (µWS) | Rejected | The fastest Node.js HTTP server, via C++ binding to µWebSockets.js. Rejected because it is not idiomatic Node.js — the C++ binding breaks the language-comparison framing. Fastify is the fastest option in pure JS. |
| .NET | Standard JIT publish | Replaced by Native AOT | Original plan. Replaced because `PublishAot=true` is a native .NET 10 feature, eliminates JIT overhead at runtime, reduces RAM and binary size. `Microsoft.Data.Sqlite` and Minimal APIs are AOT-compatible. |

---

## Target hardware

| Spec | Value |
|---|---|
| Model | Raspberry Pi 5 |
| RAM | 8 GB |
| CPU | Cortex-A76 quad-core 2.4 GHz |
| Arch | `aarch64` (`linux/arm64`) |
| Storage | SD card ≥ 32 GB |
| OS | Raspberry Pi OS Lite 64-bit (Debian Bookworm) |

### Measurement environment setup

Before any benchmark run:

1. CPU governor: `performance` (no dynamic throttling)
   ```bash
   echo performance | sudo tee /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor
   ```
2. Disable swap:
   ```bash
   sudo swapoff -a
   ```
3. Thermal cooldown: wait until core temperature ≤ baseline + 5°C between runs
4. No other significant processes running (verify with `htop`)

---

## Repository structure

```
2026-lang-self-hosted-pi/
├── mise.toml               # pinned versions for all 5 language toolchains
├── mise.lock               # committed — ensures exact reproducibility
├── Makefile                # build, setup, and clean targets
├── .gitignore
├── README.md               # user-facing README (quick start)
├── docs/
│   ├── README.md           # this file — full project context
│   └── specs/              # spec-driven: implementation contracts
│       ├── README.md       # index of all specs
│       ├── _template/
│       ├── 0001-monorepo-scaffold/
│       ├── 0002-api-contract/
│       ├── 0003-sqlite-setup/
│       ├── 0004-server-go/
│       ├── 0005-server-rust/
│       ├── 0006-server-python/
│       ├── 0007-server-nodejs/
│       ├── 0008-server-dotnet/
│       └── 0009-benchmark-harness/
├── servers/
│   ├── go/                 # Go: net/http + modernc.org/sqlite
│   ├── rust/               # Rust: Axum + sqlx
│   ├── python/             # Python: FastAPI + granian
│   ├── nodejs/             # Node.js: Fastify + better-sqlite3
│   └── dotnet/             # .NET 10: ASP.NET Core Minimal APIs (Native AOT)
├── benchmark/
│   ├── benchmark.py        # main orchestrator
│   ├── setup_db.py         # creates and seeds data/benchmark.db
│   └── wrk_post.lua        # Lua script for wrk (POST /items)
└── data/
    └── .gitkeep            # directory tracked; CSV and DB files are gitignored
```

---

## API Contract (executive summary)

All 5 servers implement **exactly** the same 4 endpoints. Any behavioral divergence
invalidates the comparison. The full contract is in
[`docs/specs/0002-api-contract/spec.md`](specs/0002-api-contract/spec.md).

### Endpoints

| Method | Path | Success status | Success body |
|---|---|---|---|
| `GET` | `/items` | 200 | `[{id, name, created_at}, …]` — `[]` if empty |
| `GET` | `/items/:id` | 200 | `{id, name, created_at}` |
| `GET` | `/items/:id` (not found) | 404 | `{"error": "not found"}` |
| `POST` | `/items` | 201 | `{id, name, created_at}` |
| `POST` | `/items` (missing `name`) | 400 | `{"error": "name is required"}` |
| `DELETE` | `/items/:id` | 204 | (no body) |
| `DELETE` | `/items/:id` (not found) | 404 | `{"error": "not found"}` |

### Schema SQLite

```sql
CREATE TABLE IF NOT EXISTS items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT    NOT NULL,
    created_at TEXT    NOT NULL   -- ISO-8601 UTC: "2026-01-01T00:00:00Z"
);
```

### Environment variable configuration

| Variable | Default | Description |
|---|---|---|
| `PORT` | `8080` | TCP port |
| `DB_PATH` | `../../data/benchmark.db` | Path to SQLite file |

### Important constraints

- **Single-process**: no server may fork or use multiple workers.
  Python uses `granian --workers 1`. Node.js does not use `cluster`.
- **No pre-loading**: no server loads all rows into memory at startup.
  Every request queries the database.
- **No authentication or rate limiting**: the goal is to measure raw server
  performance without middleware overhead.

---

## Benchmark protocol (executive summary)

The full protocol is in
[`docs/specs/0009-benchmark-harness/spec.md`](specs/0009-benchmark-harness/spec.md).

### wrk parameters

```bash
wrk -t4 -c30 -d30s -T30s -L --script benchmark/wrk_post.lua http://localhost:8080/items
```

- 4 threads, 30 concurrent connections, 30 seconds per run
- `-T30s`: socket timeout (prevents false timeouts on tail latencies)
- `-L`: latency histogram (percentiles p50, p75, p90, p99)
- Lua script: `POST /items` with body `{"name":"bench-item"}`

### Number of runs

- **N = 30** measured runs per server (discarding 3 warmup runs)
- Server order **randomized** each repetition (avoids position bias)
- Thermal cooldown between runs (idle until temp ≤ baseline + 5°C)

### Metrics collected per run

| Metric | How to measure |
|---|---|
| RPS | parse wrk stdout |
| Latency (p50-p99) | parse wrk stdout |
| Peak RAM (MB) | poll `/proc/<pid>/status` every 100 ms; take max RSS |
| Average CPU (%) | `/proc/<pid>/stat` during the wrk window |
| Startup time (s) | wall-clock: `subprocess.Popen` → first `GET /items` with 200 |
| Binary size (bytes) | `os.path.getsize()` before the run |
| `rps_per_mb` | derived: `rps / ram_peak_mb` |

### Output CSV

The harness appends one row per run to `data/benchmarks.csv` with 20 columns:

```
run_id, language, run_number, is_warmup,
rps, p50_ms, p75_ms, p90_ms, p99_ms, errors,
ram_peak_mb, cpu_avg_pct,
startup_s, binary_size_bytes,
rps_per_mb,
cpu_governor, swap_mb, pi_model, kernel_version,
timestamp_utc
```

---

## Tooling

### mise — version management

`mise` pins all language versions in `mise.toml` at the repo root.
`mise.lock` is committed to ensure exact reproducibility.

```toml
[tools]
go     = "1.26.2"
rust   = "1.95.0"
python = "3.13"
node   = "24"
dotnet = "10"
```

**Installation:**
```bash
curl https://mise.run | sh
mise install
```

**Note for the Pi:** the mise .NET plugin may not support `linux/arm64` natively.
If needed, use the official script:
```bash
curl -sSL https://dot.net/v1/dotnet-install.sh | bash -s -- --channel 10.0
```

### make — task runner

No dependencies beyond the language toolchains. Works on macOS (dev), Pi (measurement), and CI.

| Target | What it does |
|---|---|
| `make build-all` | Builds all 5 servers in sequence |
| `make build-go` | `CGO_ENABLED=0 GOARCH=arm64 GOOS=linux go build` |
| `make build-rust` | `cargo build --release --target aarch64-unknown-linux-gnu` |
| `make build-python` | Creates `.venv` + `pip install -r requirements.txt` |
| `make build-nodejs` | `npm ci` |
| `make build-dotnet` | `dotnet publish -r linux-arm64 --self-contained` |
| `make setup-db` | Creates and seeds `data/benchmark.db` with 1000 rows |
| `make clean` | Removes binaries and `data/benchmark.db` |
| `make check-env` | Validates that `wrk`, `python3`, and toolchains are on `$PATH` |

### CI (GitHub Actions)

The `.github/workflows/build.yml` workflow runs `mise install` + `make build-all` on
every push and PR. It does not run the benchmark (requires the physical Pi).

---

## Implementation order (dependency graph)

```
0001 (scaffold) ──────────────────────────────────────── general prerequisite
0002 (api-contract) ──────────────────────────────────── shared contract
    │
    └─── 0003 (sqlite-setup) ─────────────────────────── shared DB
             │
             ├─── 0004 (server-go)     ─────────────────┐
             ├─── 0005 (server-rust)   ─────────────────┤
             ├─── 0006 (server-python) ─────────────────┼─── 0009 (benchmark-harness)
             ├─── 0007 (server-nodejs) ─────────────────┤
             └─── 0008 (server-dotnet) ─────────────────┘
```

Specs 0004-0008 are independent of each other and can be implemented in parallel.

---

## Design decisions (for agent context)

### Why single-process for all servers?

To compare languages fairly, each server must use exactly one process. Multiple workers
or forked processes amplify RAM consumption proportionally to the number of workers,
making the comparison dependent on configuration rather than language characteristics.

### Why SQLite instead of PostgreSQL?

The study focuses on embedded/edge hardware where an external database may not be
available. Embedded SQLite is the real-world use case. It also eliminates the variable
of network latency to the database.

### Why pre-populate with 1000 rows?

1000 rows is sufficient for `GET /items` to return a non-trivial payload (~50 KB JSON),
exercising serialization. It is small enough not to distort startup time or RAM usage.

### Why `rps_per_mb` as the primary metric?

Raw throughput (RPS) favors languages with higher RAM usage (more cache, buffers,
pre-allocation). Pure RAM footprint favors languages with lower throughput. `rps_per_mb`
captures the trade-off in a single dimension and is directly relevant for deciding which
language to use on a Pi with 8 GB shared across multiple services.

### Why wrk instead of k6 or ab?

`wrk` is available as a native package on Pi OS, generates efficient load with few client
resources, and Lua script support allows POST with JSON body without configuration overhead.
`k6` would introduce a JavaScript runtime dependency on the load-generation client.

---

## What is NOT in this repository

- Statistical analysis of the data (R/Python scripts in the research repository)
- The LaTeX paper (in `woliveiras/research/papers/2026-lang-self-hosted-pi/`)
- Measured data (`data/*.csv` and `data/*.db` are gitignored — collected on the Pi)
- Pi OS provisioning scripts

---

## Spec index

| Spec | Description |
|---|---|
| [0001 — Monorepo Scaffold](specs/0001-monorepo-scaffold/spec.md) | mise, Makefile, .gitignore, CI |
| [0002 — API Contract](specs/0002-api-contract/spec.md) | Full HTTP contract (all servers) |
| [0003 — SQLite Setup](specs/0003-sqlite-setup/spec.md) | setup_db.py, schema, 1000 seed rows |
| [0004 — Server: Go](specs/0004-server-go/spec.md) | net/http + modernc.org/sqlite |
| [0005 — Server: Rust](specs/0005-server-rust/spec.md) | Axum 0.8.9 + sqlx |
| [0006 — Server: Python](specs/0006-server-python/spec.md) | FastAPI + granian single worker |
| [0007 — Server: Node.js](specs/0007-server-nodejs/spec.md) | Fastify 5 + better-sqlite3 |
| [0008 — Server: .NET](specs/0008-server-dotnet/spec.md) | ASP.NET Core 10 Minimal APIs + Kestrel |
| [0009 — Benchmark Harness](specs/0009-benchmark-harness/spec.md) | benchmark.py, wrk, CSV schema |
