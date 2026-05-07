# Language Runtime Efficiency on Self-Hosted ARM Hardware

A reproducible benchmark study comparing Go, Rust, Python, Node.js, and .NET on a
Raspberry Pi 5 (arm64), measuring throughput, latency, RAM footprint, CPU usage,
startup time, and binary size across a shared CRUD HTTP API backed by SQLite.

## Research questions

1. Which language runtime delivers the highest requests-per-second per MB of RAM?
2. What is the latency profile (p50/p90/p99) of each server under 50 concurrent connections?
3. How do startup time and binary size differ across languages?
4. What is the CPU efficiency (rps per % CPU) of each runtime?

## Prerequisites

| Tool | Version | Install |
|---|---|---|
| mise | latest | `brew install mise` |
| Go | 1.26.2 | via `mise install` |
| Rust | 1.95.0 | via `mise install` |
| Python | 3.13 | via `mise install` |
| Node.js | 24 | via `mise install` |
| .NET | 10 | via `mise install` |
| wrk | any | `sudo apt install wrk` (Pi only) |

## Quick start

```bash
# 1. Install all toolchains
mise install

# 2. Verify environment
make check-env

# 3. Build all server binaries (cross-compiled for linux/arm64)
make build-all

# 4. Copy binaries to Pi, then on the Pi:
make setup-db
python3 benchmark/benchmark.py --runs 30 --warmup 3
```

## Repository structure

```
servers/
  go/         Go server (net/http + modernc sqlite)
  rust/       Rust server (Axum + sqlx)
  python/     Python server (FastAPI + granian)
  nodejs/     Node.js server (Fastify + better-sqlite3)
  dotnet/     .NET server (ASP.NET Core Minimal API, Native AOT)
benchmark/
  benchmark.py    Orchestrator harness
  setup_db.py     DB creation and seeding
  wrk_post.lua    wrk Lua POST payload
data/
  benchmarks.csv  (generated — gitignored)
  benchmark.db    (generated — gitignored)
docs/
  specs/          Spec-driven design documents
```

## Makefile targets

| Target | Description |
|---|---|
| `make build-all` | Build all five servers (linux/arm64) |
| `make build-go` | Build Go server |
| `make build-rust` | Build Rust server |
| `make build-python` | Create Python venv + install deps |
| `make build-nodejs` | Install Node.js deps via npm ci |
| `make build-dotnet` | Publish .NET Native AOT binary |
| `make setup-db` | Create and seed benchmark.db with 1000 rows |
| `make clean` | Remove all build artifacts and generated data |
| `make check-env` | Verify all required tools are on PATH |

## Study design

See [research/papers/2026-lang-self-hosted-pi](../research/papers/2026-lang-self-hosted-pi/study_design.md)
for the full experimental protocol, statistical methods, and threat analysis.
