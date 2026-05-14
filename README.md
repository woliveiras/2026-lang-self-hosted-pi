# Language Runtime Efficiency on Self-Hosted ARM Hardware

A reproducible benchmark study comparing Go, Rust, Python, Node.js, and .NET on a
Raspberry Pi 5 (ARM64), measuring throughput, latency, RAM footprint, startup time,
binary size, and energy consumption across a shared CRUD HTTP API backed by SQLite.

## Research questions

- **RQ1** — What is the RAM footprint (idle and under load) of each runtime on ARM64?
- **RQ2** — What is the throughput-to-RAM ratio (req/s per MB) for each runtime?
- **RQ3** — How do startup time and binary size compare across languages?
- **RQ4** — Is there a statistically significant difference in energy per request?

## Repository structure

```
servers/
  go/           Go server (net/http + modernc sqlite)
  rust/         Rust server (Axum + sqlx)
  python/       Python server (FastAPI + granian)
  nodejs/       Node.js server (Fastify + better-sqlite3)
  dotnet/       .NET 10 server (Minimal APIs + Kestrel, Native AOT)
benchmark/
  benchmark.py    Benchmark harness (orchestrates all servers, writes CSV)
  setup_db.py     Creates and seeds the SQLite database (1000 rows)
  wrk_post.lua    wrk Lua script for POST /items
  wrk_get_list.lua wrk Lua script for GET /items (list)
  wrk_get_one.lua  wrk Lua script for GET /items/:id (single)
  wrk_put.lua      wrk Lua script for PUT /items/:id (update)
  wrk_delete.lua   wrk Lua script for DELETE /items/:id
  wrk_runner.py   Remote load-generator companion (runs on Mac)
analysis/
  analyze.py    Statistical analysis + plots (pandas, scipy, matplotlib)
data/
  benchmarks.csv  Collected results (generated, not committed)
docs/specs/     Spec-driven development specs (0001–0009)
```

---

## A — Local validation on macOS (pipeline check only)

> Data produced here is **not valid for the paper**. Use this to validate the
> harness before running on the Raspberry Pi.

### Prerequisites

```bash
# 1. wrk (load generator)
brew install wrk

# 2. Rust (if not installed)
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh

# 3. All other toolchains via mise
brew install mise && mise install
```

### Run

```bash
# Build for native macOS (no cross-compilation)
make build-local

# Seed the database
make setup-db

# Pilot: 2 runs, no warmup, go + nodejs only, POST only (fast)
python3 benchmark/benchmark.py --runs 2 --warmup 0 --languages go,nodejs --endpoints post

# Check the output
cat data/benchmarks.csv
```

Expected: CSV file with 2 rows per language per endpoint, all columns populated.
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
| Load generator | `wrk` running on a separate Mac, coordinated with the Pi via SSH (`wrk_runner.py`). This avoids CPU contention between the server and load generator. The Mac sends requests over the local network; documented as a threat to validity in the paper. |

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
# wrk and tmux (not managed by mise)
sudo apt update && sudo apt install -y wrk curl tmux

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
cat data/benchmarks.csv
```

### Full collection — RQ1–RQ4 (with PMIC power sampling)

Power consumption is measured natively via the Pi 5's onboard PMIC (DA9091)
using `vcgencmd pmic_read_adc`, the official Raspberry Pi diagnostic interface.
No external instrument is required.

The benchmark exercises 5 HTTP endpoints per language: POST, GET (list),
GET (single), PUT, and DELETE. Each endpoint uses a dedicated wrk Lua script.

> **Pre-flight:** delete any pre-existing `data/benchmarks.csv` from a previous
> session before a fresh collection. The harness writes the header only when
> the file does not exist, so an old file with a different schema would silently
> drop columns (`extrasaction="ignore"`).
>
> ```bash
> rm -f data/benchmarks.csv
> rm -rf /tmp/bench-server-logs   # clear stale server stderr logs
> ```

The benchmark uses a split-machine setup: the Pi runs the servers and
orchestrator (`benchmark.py`), while a Mac runs the load generator
(`wrk_runner.py`) to avoid CPU contention.

**On the Mac** (load generator):

```bash
python3 benchmark/wrk_runner.py \
  --pi chinelo@pi.local \
  --pi-ip pi.local \
  --lua-dir benchmark/
```

**On the Pi** (orchestrator):

```bash
python3 benchmark/benchmark.py --runs 30 --warmup 3 --remote-wrk wait
```

This runs **5 languages x 5 endpoints x 30 measured runs = 750 data points**
(plus 75 warmup runs discarded).

> **Recommended:** run inside a `tmux` session so the benchmark survives SSH disconnections.
> ```bash
> tmux new -s benchmark
> python3 benchmark/benchmark.py --runs 30 --warmup 3 --remote-wrk wait
> # Ctrl+B, D to detach; tmux attach -t benchmark to resume
> ```

To benchmark a subset of endpoints:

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
scp chinelo@pi.local:~/2026-lang-self-hosted-pi/data/benchmarks.csv data/benchmarks.csv
```

Verify integrity:

```bash
wc -l data/benchmarks.csv                            # expected: 826 (1 header + 5 langs × 5 endpoints × 33 runs)
head -1 data/benchmarks.csv | tr ',' '\n' | wc -l    # expected: 24 columns
awk -F, 'NR>1 && $4=="false" {print $2}' data/benchmarks.csv | sort | uniq -c  # expected: 150 per language (30 runs × 5 endpoints)
```

Optionally, retrieve server stderr logs (useful if any run was skipped):

```bash
scp -r pi@pi.local:/tmp/bench-server-logs ./bench-server-logs
```

---

## C — Statistical analysis

```bash
# Install analysis dependencies
pip install pandas scipy matplotlib scikit-posthocs

# Run analysis (reads data/benchmarks.csv, writes analysis/plots/)
python3 analysis/analyze.py

# Custom CSV path or output directory
python3 analysis/analyze.py --csv data/benchmarks.csv --output-dir analysis/plots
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

## D — Build the paper (LaTeX)

```bash
cd ../research/papers/2026-lang-self-hosted-pi
pdflatex paper.tex && pdflatex paper.tex && open paper.pdf
```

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
- [research/papers/2026-lang-self-hosted-pi/study_design.md](../research/papers/2026-lang-self-hosted-pi/study_design.md) — Full research plan and methodology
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
