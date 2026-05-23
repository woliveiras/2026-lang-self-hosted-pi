# 2026-lang-self-hosted-pi — Project Context

This document is the single source of context for anyone (human or agent) working in
this repository. Read it before touching any code.

---

## What this project is

This repository contains the **HTTP server implementations**, **benchmark harness**,
analysis scripts, and reproducibility documentation for an empirical study comparing
programming languages on resource-constrained edge hardware.

The study compares Go, Rust, Python, Node.js, and .NET on a **Raspberry Pi 5 (16 GB RAM,
arm64)**, running a realistic workload: an HTTP server with CRUD operations on SQLite.
The goal is to answer, with measured data, which language offers the best balance
between performance and memory consumption in this context.

The repository is now open source. The preprint is being prepared for arXiv and will
be linked from the root README when it is public.

---

## Research questions (summary)

| # | Question |
|---|---|
| RQ1 | Which language has the lowest RAM footprint at idle and under load? |
| RQ2 | Which language offers the best balance between throughput and RAM? (metric: `rps_per_mb = rps / ram_peak_mb`) |
| RQ3 | Which language has the shortest startup time and smallest deployable artifact? |
| RQ4 | Which language consumes the least energy per request on the Pi 5? |
| RQ5 | How does throughput scale with increasing concurrency (c=30–240), and where does each runtime saturate on 4-core ARM64 hardware? |
| RQ6 | What are the memory allocation dynamics (heap growth, GC behavior, steady-state RSS) under sustained load for each runtime? |

The key study metric is **`rps_per_mb`**: requests per second divided by peak RAM in MB.
It operationalizes "best balance" in a measurable and falsifiable way.

---

## Hypotheses evaluated

The experiment narrows the original expectations into two testable Go-centered
hypotheses:

- **H1**: Go has the best throughput-to-RAM ratio among the selected stacks.
- **H2**: Go has competitive raw throughput and startup time.

The broader early expectation that Go would dominate all resource-efficiency metrics
was split during study design so the throughput-to-RAM claim could be evaluated
separately from the weaker competitiveness claim.

---

## Language and version matrix

Runtime versions come from `mise.toml`; dependency versions come from each server's
manifest or lockfile as of 2026-05-23.

| Language | Version | HTTP Framework | SQLite Driver |
|---|---|---|---|
| Go | **1.26.2** | `net/http` (stdlib) | `modernc.org/sqlite v1.33.1` (pure Go, no CGo) |
| Rust | **1.95.0** | Axum **0.8.9** | `sqlx 0.8.6` with `sqlite` feature + `runtime-tokio` |
| Python | **3.13** | FastAPI **0.115.12** + granian **2.7.4** | `sqlite3` (builtin) |
| Node.js | **24 LTS** | Fastify **5.8.5** | `node:sqlite` (`DatabaseSync`) |
| .NET | **10.0 LTS** | ASP.NET Core Minimal APIs + Kestrel (Native AOT) | `Microsoft.Data.Sqlite` 9.x |

### Why these framework choices?

- **Go `net/http`**: no external framework — the stdlib is sufficient and eliminates
  performance variables introduced by frameworks.
- **Rust Axum**: the most widely adopted framework in the async Rust ecosystem in 2026; built on Tokio.
- **Python FastAPI + granian**: FastAPI represents the mature Python API ecosystem.
  `granian` is a Rust-implemented ASGI server, so the Python result should be interpreted
  as a FastAPI deployment stack rather than a pure-Python runtime measurement. It is kept
  because it preserves the ASGI application code and is a drop-in server replacement, but
  the native server component is a documented threat to construct validity (see paper).
- **Node.js Fastify**: ~2-3x faster than Express in benchmarks; represents the
  current best practice for Node.js HTTP.
- **.NET Minimal APIs + Native AOT**: lower overhead than MVC; Kestrel is one of the fastest HTTP
  servers in the .NET ecosystem. `PublishAot=true` is a native .NET 10 feature that eliminates
  the JIT at runtime, reducing startup time, RAM, and binary size — ideal for resource-constrained hardware.

### Why `modernc.org/sqlite` instead of `mattn/go-sqlite3`?

`mattn/go-sqlite3` requires CGo, which complicates cross-compilation to `linux/arm64`
from macOS. `modernc.org/sqlite` is a pure-Go transpilation of SQLite's C source (via
`ccgo`), no CGo, that cross-compiles trivially with `CGO_ENABLED=0 GOARCH=arm64 GOOS=linux`.

**Construct validity note:** the transpiled code does not benefit from the same compiler
optimisations (vectorisation, inlining) that GCC/Clang apply to native C SQLite. Published
micro-benchmarks show 10–40% lower throughput than CGo-based `mattn/go-sqlite3` on write
workloads. All other stacks (Rust, Python, Node.js, .NET) link against natively compiled C
SQLite, creating an asymmetry on database-bound endpoints. The bias direction is *against*
Go (understates Go's potential), making H1/H2 conclusions more conservative.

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
| Python | uvicorn | Replaced by granian | Original choice. Replaced because granian preserves the FastAPI/ASGI application while representing a high-performance deployment stack. This is not methodologically neutral: because granian is implemented in Rust, the result is interpreted as FastAPI+granian stack performance, not pure-Python HTTP-server performance. Documented as a construct validity threat. |
| Node.js | hyper-express (µWS) | Rejected | The fastest Node.js HTTP server, via C++ binding to µWebSockets.js. Rejected because it is not idiomatic Node.js — the C++ binding breaks the language-comparison framing. Fastify is the fastest option in pure JS. |
| .NET | Standard JIT publish | Replaced by Native AOT | Original plan. Replaced because `PublishAot=true` is a native .NET 10 feature, eliminates JIT overhead at runtime, reduces RAM and binary size. `Microsoft.Data.Sqlite` and Minimal APIs are AOT-compatible. |

---

## Target hardware

| Spec | Value |
|---|---|
| Model | Raspberry Pi 5 |
| RAM | 16 GB |
| CPU | Cortex-A76 quad-core 2.4 GHz |
| Arch | `aarch64` (`linux/arm64`) |
| Storage | NVMe SSD via PCIe adapter |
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
│   ├── nodejs/             # Node.js: Fastify + node:sqlite
│   └── dotnet/             # .NET 10: ASP.NET Core Minimal APIs (Native AOT)
├── benchmark/
│   ├── benchmark.py        # main orchestrator
│   ├── setup_db.py         # creates and seeds data/benchmark.db
│   ├── wrk_*.lua           # endpoint-specific wrk scripts
│   └── wrk_runner.py       # remote load-generator companion
├── analysis/
│   ├── analyze.py          # statistical analysis and plots
│   └── Dockerfile          # reproducible analysis container
├── scripts/
│   ├── run_on_mac.sh       # Mac-side wrk runner
│   └── run_on_pi.sh        # Pi-side collection protocol
└── data/
  ├── benchmarks_*.csv    # collected benchmark outputs
  └── benchmark.db        # generated SQLite database
```

---

## API Contract (executive summary)

All 5 primary servers implement **exactly** the same 5 CRUD endpoints. Any behavioral divergence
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
| `PUT` | `/items/:id` | 200 | `{id, name, created_at}` |
| `PUT` | `/items/:id` (missing `name`) | 400 | `{"error": "name is required"}` |
| `PUT` | `/items/:id` (not found) | 404 | `{"error": "not found"}` |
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

- **Primary comparison**: Go, Rust, Node.js, and .NET run as single server processes.
  Python's main configuration uses granian workers for the full collection, with
  `python-1w` retained as the single-worker appendix reference. Node.js does not use
  `cluster`.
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

- **N = 50** measured runs per cell in the full collection script (discarding 3 warmup runs); configurable with `RUNS` or `--runs`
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
| Energy per request | derived from Pi 5 PMIC power samples and wrk request count |
| Heap snapshot path | optional per-run RSS/Pss/VmData/CPU time series JSON |

### Output CSV

The harness writes one row per run to a timestamped `data/benchmarks_*.csv` file with 29 columns:

```
run_id, language, endpoint, run_number, is_warmup,
rps, p50_ms, p75_ms, p90_ms, p99_ms, errors,
ram_idle_mb, ram_peak_mb, cpu_avg_pct,
startup_s, binary_size_bytes,
rps_per_mb,
avg_power_w, energy_per_req_mj,
cpu_governor, swap_mb, pi_model, kernel_version,
timestamp_utc,
connections, cold_cache, pss_peak_kb, vm_data_peak_kb,
heap_snapshot_path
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
language to use on a Pi with finite RAM shared across multiple services.

### Why wrk instead of k6 or ab?

`wrk` is available as a native package on Pi OS, generates efficient load with few client
resources, and Lua script support allows POST with JSON body without configuration overhead.
`k6` would introduce a JavaScript runtime dependency on the load-generation client.

---

## What is NOT in this repository

- Pi OS image provisioning automation
- External network or power instrumentation beyond the Pi 5 PMIC readings
- Raw temporary files from interrupted benchmark runs unless copied into `data/`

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
| [0007 — Server: Node.js](specs/0007-server-nodejs/spec.md) | Fastify 5 + node:sqlite |
| [0008 — Server: .NET](specs/0008-server-dotnet/spec.md) | ASP.NET Core 10 Minimal APIs + Kestrel |
| [0009 — Benchmark Harness](specs/0009-benchmark-harness/spec.md) | benchmark.py, wrk, CSV schema |
