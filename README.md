# Throughput per Megabyte: A Pilot Benchmark of Language-Stack Efficiency for Self-Hosted HTTP Services on a Raspberry Pi 5

A reproducible benchmark study comparing Go, Rust, Python, Node.js, and .NET on a
Raspberry Pi 5 (ARM64), measuring throughput, latency, RAM footprint, startup time,
binary size, and energy consumption across a shared CRUD HTTP API backed by SQLite.

This repository contains the server implementations, benchmark harness, analysis scripts, and reproducibility documentation needed to inspect or rerun the experiment. The preprint is being prepared for arXiv and will be linked here when it is public.

In some examples here I used Mac-specific commands (e.g. `brew`, `wrk` on the load generator) for convenience, but the core benchmark protocol is designed to be portable to any Linux host and load generator that can run `wrk` and coordinate with the Pi over SSH.

## What is being compared

All stacks implement the same SQLite-backed HTTP API and are exercised by the same
benchmark harness.

| Stack | HTTP layer | SQLite layer |
|---|---|---|
| Go | `net/http` | `modernc.org/sqlite` |
| Rust | Axum | sqlx |
| Python | FastAPI + granian | `sqlite3` |
| Node.js | Fastify | node:sqlite |
| .NET | ASP.NET Core Minimal APIs + Kestrel, Native AOT | Microsoft.Data.Sqlite |

The primary efficiency metric is `rps_per_mb`: requests per second divided by peak
RSS in MB. The harness also records latency percentiles, idle and peak memory, CPU
usage, startup time, binary size, Pi 5 PMIC power, and energy per request.

## Research questions

- **RQ1** — What is the RAM footprint (idle and under load) of each runtime on ARM64?
- **RQ2** — What is the throughput-to-RAM ratio (req/s per MB) for each runtime?
- **RQ3** — How do startup time and binary size compare across languages?
- **RQ4** — Is there a statistically significant difference in energy per request?
- **RQ5** — How does throughput scale with increasing concurrency (c=30–240), and at what point does each runtime saturate on 4-core ARM64 hardware?
- **RQ6** — What are the memory allocation dynamics (heap growth, GC behavior, steady-state RSS) under sustained load for each runtime?

## Repository structure

```
Makefile      Build, setup, cleanup, and environment-check targets
mise.toml     Pinned language runtime versions
servers/
  go/           Go server (net/http + modernc sqlite)
  rust/         Rust server (Axum + sqlx)
  python/       Python server (FastAPI + granian)
  nodejs/       Node.js server (Fastify + node:sqlite)
  dotnet/       .NET 10 server (Minimal APIs + Kestrel, Native AOT)
benchmark/
  benchmark.py    Benchmark harness (orchestrates all servers, writes CSV)
  setup_db.py     Creates and seeds the SQLite database (1000 rows)
  wrk_*.lua      Endpoint and mixed-workload wrk Lua scripts
  wrk_runner.py   Remote load-generator companion (runs on Mac)
analysis/
  analyze.py       Statistical analysis + plots (pandas, scipy, matplotlib)
  analyze_heap.py  Heap snapshot analysis
  ci95.py          Confidence interval helper
  Dockerfile       Reproducible analysis container
  requirements.txt Analysis dependencies
data/
  benchmarks_*.csv   Collected benchmark outputs
  bench-server-logs/ Server stderr logs from benchmark runs
  heap-profiles/     Native heap profile artifacts
  heap-snapshots/    Per-run memory time-series JSON
docs/
  README.md      Full project context
  specs/         Spec-driven implementation contracts (0001–0009)
scripts/
  run_on_mac.sh          Starts the off-Pi wrk load generator
  run_on_pi.sh           Runs the Pi-side collection protocol
  run_full_benchmark.sh  Legacy/local full collection wrapper
  collect_firmware.sh    Captures Pi firmware metadata
```

## Quick start

Use the local path first to check that the toolchains, servers, database seed, and
CSV writing pipeline work. Local numbers are only a smoke test; use the Raspberry Pi
protocol below for comparable measurements.

```bash
brew install wrk mise
mise install
mise exec -- make check-env
mise exec -- make build-local
mise exec -- make setup-db
mise exec -- python3 benchmark/benchmark.py \
  --runs 2 \
  --warmup 0 \
  --languages go,nodejs \
  --endpoints post \
  --no-power
```

To reproduce the full Raspberry Pi experiment, use the two-machine protocol below:
the Pi runs the servers and measurement harness, while another load generator
runs `wrk` over the network.

---

## A — Local validation on macOS (pipeline check only)

> Data produced here is **not comparable to the Raspberry Pi measurements**. Use this
> only to validate the build, database seed, server startup, and CSV pipeline.

### Prerequisites

```bash
# wrk + version manager
brew install wrk mise

# All language toolchains from mise.toml
mise install
```

### Run

```bash
# Build for native macOS (no cross-compilation)
mise exec -- make build-local

# Seed the database
mise exec -- make setup-db

# Pilot: 2 runs, no warmup, go + nodejs only, POST only (fast)
mise exec -- python3 benchmark/benchmark.py --runs 2 --warmup 0 --languages go,nodejs --endpoints post --no-power

# Check the latest output
ls -t data/benchmarks_*.csv | head -1
```

Expected: a timestamped CSV file in `data/` with 2 rows per language per endpoint.
RPS and RAM values will differ from Pi results — that is expected.

---

## B — Full data collection on Raspberry Pi 5

### Hardware setup

| Component | Specification |
|---|---|
| Board | Raspberry Pi 5 (16 GB) |
| SoC | BCM2712 (4× Cortex-A76 @ 2.4 GHz) |
| RAM | 16 GB LPDDR4X-4267 (~34 GB/s bandwidth) |
| Storage | Fanxiang S500 Pro 256 GB NVMe M.2 PCIe Gen3×4 (up to 3,000 MB/s) |
| NVMe adapter | Geekworm X1001 PCIe-to-M.2 NVMe SSD Shield |
| Case | Geekworm P579-H500 with active cooler |
| PSU | Official Raspberry Pi 5 USB-C 27 W (5.1V/5A PD profile) |
| USB-C cable | UGREEN UNO PD100W (20V/5A, 5A e-marked, USB 2.0 data, 0.5m) |
| Power measurement | Onboard PMIC (DA9091) via `vcgencmd pmic_read_adc` |
| OS | Raspberry Pi OS Lite 64-bit (Debian-based, headless) |
| Load generator | `wrk` running on a separate Mac, coordinated with the Pi via SSH (`wrk_runner.py`). This avoids CPU contention between the server and load generator. The Mac sends requests over the local network, so network conditions should be kept stable across runs. |

1. Flash Raspberry Pi OS Lite 64-bit (headless) to the NVMe SSD.
2. Boot, enable SSH, connect to local network.
3. Clone this repository on the Pi:
   ```bash
   git clone https://github.com/woliveiras/2026-lang-self-hosted-pi
   cd 2026-lang-self-hosted-pi
   ```

### System isolation (run once per session)

```bash
# CPU governor: performance
sudo apt install linux-cpupower
sudo cpupower frequency-set -g performance

# Disable swap
# Pi OS Bookworm uses zram — swapoff -a is not enough; mask the unit permanently
sudo swapoff /dev/zram0 2>/dev/null || true
sudo systemctl mask zramswap
sudo systemctl mask dphys-swapfile

# Stop non-essential services and mask them to prevent re-activation
sudo systemctl stop bluetooth avahi-daemon.socket avahi-daemon
sudo systemctl mask bluetooth
```

### Verify power stability

The Pi 5 requires a stable 5V/5A supply. Undervoltage during a run invalidates
the data for that session.

```bash
# Clear historical throttle flags
sudo reboot

# After reboot, before any benchmark run:
vcgencmd get_throttled
# Expected: throttled=0x0

# Stress test under sustained load (in another terminal):
sudo apt install -y stress-ng
stress-ng --cpu 4 --timeout 60s

# While stress-ng runs, in a second terminal:
watch -n 1 vcgencmd get_throttled
```

Bit reference for `vcgencmd get_throttled`:

| Bit | Hex | Meaning |
|---|---|---|
| 0 | `0x1` | Undervoltage detected (now) |
| 1 | `0x2` | ARM frequency capped (now) |
| 2 | `0x4` | Currently throttled |
| 3 | `0x8` | Soft temperature limit active |
| 16 | `0x10000` | Undervoltage has occurred since boot |
| 17 | `0x20000` | ARM frequency capping has occurred since boot |
| 18 | `0x40000` | Throttling has occurred since boot |
| 19 | `0x80000` | Soft temperature limit has occurred since boot |

If any of bits 0–3 appears during the stress test, the run is invalid. Try a
shorter cable, replace the PSU, or verify the PSU advertises the 5.1V/5A PD
profile required by the Pi 5.

### Install tools on the Pi

```bash
# curl and tmux (not managed by mise); wrk runs on the Mac in the split-machine protocol
sudo apt update && sudo apt install -y curl tmux

# mise — manages Go, Rust, Python, Node.js, and .NET versions from mise.toml
curl https://mise.run | sh
echo 'eval "$(~/.local/bin/mise activate bash)"' >> ~/.bashrc
source ~/.bashrc

# Install all toolchains declared in mise.toml
mise install
```

### Build all servers

```bash
# On the Raspberry Pi (native arm64): use build-local
# build-all cross-compiles Rust to aarch64-unknown-linux-gnu, placing the binary
# in target/aarch64-unknown-linux-gnu/release/ instead of target/release/,
# which the benchmark harness does not find.
make build-local
```

### Seed the database

```bash
make setup-db
```

### Pilot run (validate pipeline — 5 runs, 1 warmup)

```bash
# Single language, single endpoint (fast)
python3 benchmark/benchmark.py --runs 5 --warmup 1 --languages go --endpoints post --remote-wrk wait
ls -t data/benchmarks_*.csv | head -1
```

### Full collection — RQ1–RQ6

Power consumption is measured natively via the Pi 5's onboard PMIC (DA9091)
using `vcgencmd pmic_read_adc`, the official Raspberry Pi diagnostic interface.
No external instrument is required.

The benchmark exercises 5 HTTP endpoints per language: POST, GET (list),
GET (single), PUT, and DELETE. Each endpoint uses a dedicated wrk Lua script.

> **Pre-flight:** remove stale generated files when starting a fresh collection.
> The harness writes timestamped CSV files, so old outputs are easy to keep by
> copying them elsewhere first.
>
> ```bash
> rm -f data/benchmarks_*.csv
> rm -rf data/bench-server-logs   # clear stale server stderr logs
> ```

The benchmark uses a split-machine setup: the Pi runs the servers and
orchestrator (`benchmark.py`), while a Mac runs the load generator
(`wrk_runner.py`) to avoid CPU contention.

**On the Mac** (load generator):

```bash
PI_HOST=pi-user@pi-hostname.local PI_IP=pi-hostname.local bash scripts/run_on_mac.sh
```

**On the Pi** (orchestrator):

```bash
bash scripts/run_on_pi.sh
```

The default script collects the full experiment dataset: Go, Rust, Python, Python
single-worker, Node.js, and .NET across the CRUD endpoints plus a mixed workload,
with a concurrency sweep and heap artifacts for follow-up analysis.

> **Recommended:** run inside a `tmux` session so the benchmark survives SSH disconnections.
> ```bash
> tmux new -s benchmark
> python3 benchmark/benchmark.py --runs 30 --warmup 3 --remote-wrk wait
> # Ctrl+B, D to detach; tmux attach -t benchmark to resume
> ```

For a smaller manual run without the wrapper script:

```bash
python3 benchmark/benchmark.py --runs 30 --warmup 3 --endpoints post,get_list --remote-wrk wait
```

The harness samples the PMIC at 1 Hz during each `wrk` window and computes
total SoC power as the sum of per-rail current × voltage products. Energy per
request is derived as $(\bar{P} \times t) / N$ where $\bar{P}$ is the average
power over the load window, $t$ is the wrk duration, and $N$ is the total
request count.

**Disable power sampling** (if `vcgencmd` is unavailable, e.g. macOS local
validation):

```bash
python3 benchmark/benchmark.py --runs 30 --warmup 3 --no-power
```

---

## B.1 — Retrieve data from the Pi

After the benchmark completes, copy the CSV to your development machine:

```bash
# From macOS (replace IP/hostname as needed)
scp 'pi-user@pi-hostname.local:~/2026-lang-self-hosted-pi/data/benchmarks_*.csv' data/
```

Verify integrity:

```bash
latest_csv="$(ls -t data/benchmarks_*.csv | head -1)"
wc -l "$latest_csv"
head -1 "$latest_csv" | tr ',' '\n' | wc -l    # expected: 29 columns for the current harness
awk -F, 'NR>1 && $5=="false" {print $2}' "$latest_csv" | sort | uniq -c
```

Optionally, retrieve server stderr logs (useful if any run was skipped):

```bash
scp -r pi-user@pi-hostname.local:~/2026-lang-self-hosted-pi/data/bench-server-logs ./bench-server-logs
```

---

## C — Statistical analysis

```bash
# Install analysis dependencies
pip install -r analysis/requirements.txt

# Run analysis (pass the CSV collected from the Pi)
latest_csv="$(ls -t data/benchmarks_*.csv | head -1)"
python3 analysis/analyze.py --csv "$latest_csv"

# Custom CSV path or output directory
python3 analysis/analyze.py --csv "$latest_csv" --output-dir analysis/plots
```

Output files in `analysis/plots/`:
- `descriptive_stats.csv` — mean, SD, median, IQR per metric per language
- `normality_tests.csv` — Shapiro-Wilk results
- `kruskal_wallis.csv` — omnibus H test per metric
- `dunn_<metric>.csv` — Dunn post-hoc (Bonferroni corrected)
- `cohens_d_<metric>.csv` — pairwise effect sizes
- `spearman_rps_energy.csv` — RPS vs energy correlation (RQ4)
- `scatter_rps_vs_ram.png` — efficiency frontier plot
- `bar_rps.png`, `bar_ram_peak_mb.png`, `bar_startup_s.png`, `bar_rps_per_mb.png`, `bar_p99_ms.png`

---

## Citation

The arXiv preprint is coming soon. Until then, cite this repository by URL and commit
hash for reproducibility.

```text
William de Oliveira Souza. Throughput per Megabyte: A Pilot Benchmark of Language-Stack Efficiency for Self-Hosted HTTP Services on a Raspberry Pi 5. 2026.
GitHub repository, 2026. https://github.com/woliveiras/2026-lang-self-hosted-pi
```

## License

This repository uses a dual-license model:

- Code, scripts, benchmark harness, and server implementations are licensed under the [MIT License](LICENSE).
- Documentation, benchmark data, analysis outputs, tables, figures, and other research artifacts are licensed under the [Creative Commons Attribution 4.0 International License (CC BY 4.0)](LICENSE-CC-BY-4.0).

---

## Makefile targets

| Target | Description |
|---|---|
| `make build-all` | Cross-compile all servers for `linux/arm64` (for Pi) |
| `make build-local` | Build for native macOS (pipeline validation only) |
| `make setup-db` | Create and seed `data/benchmark.db` with 1000 rows |
| `make clean` | Remove all build artifacts and generated data |
| `make check-env` | Verify required tools are installed |

---

## Related

- [docs/specs/README.md](docs/specs/README.md) — Spec index (0001–0009)
