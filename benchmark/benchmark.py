#!/usr/bin/env python3
"""
benchmark.py — Benchmark harness for the 2026-lang-self-hosted-pi study.

Orchestrates Go, Rust, Python, Node.js, and .NET HTTP servers on a
Raspberry Pi 5, measures throughput/latency/RAM/CPU/startup, and writes
results to a CSV file.

Usage:
    python3 benchmark/benchmark.py [OPTIONS]

Options:
    --runs INT       Measured runs per server (default: 30)
    --warmup INT     Warmup runs to discard (default: 3)
    --port INT       Port servers listen on (default: 8080)
    --output PATH    Output CSV (default: data/benchmarks.csv)
    --languages LIST Comma-separated subset: go,rust,python,nodejs,dotnet

Requirements (on Pi):
    sudo apt install wrk
    All server binaries must be pre-built (make build-all).

Note: RAM/CPU polling uses /proc on Linux. On macOS the harness falls back
to `ps` so local testing and CI are supported.
"""

import argparse
import csv
import os
import platform
import random
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).parent.parent
BENCHMARK_DIR = REPO_ROOT / "benchmark"
SERVERS_DIR = REPO_ROOT / "servers"
DATA_DIR = REPO_ROOT / "data"
SETUP_DB_SCRIPT = BENCHMARK_DIR / "setup_db.py"
WRK_LUA_SCRIPT = BENCHMARK_DIR / "wrk_post.lua"

# Endpoint-specific wrk Lua scripts and URL paths.
# Each entry: (lua_script_path, url_path_suffix)
# The url_path_suffix is appended to http://host:port.
ENDPOINT_CONFIGS: dict[str, tuple[Path, str]] = {
    "post":     (BENCHMARK_DIR / "wrk_post.lua",     "/items"),
    "get_list": (BENCHMARK_DIR / "wrk_get_list.lua",  "/items"),
    "get_one":  (BENCHMARK_DIR / "wrk_get_one.lua",   "/items"),  # Lua script cycles IDs
    "put":      (BENCHMARK_DIR / "wrk_put.lua",       "/items"),  # Lua script cycles IDs
    "delete":   (BENCHMARK_DIR / "wrk_delete.lua",    "/items"),  # Lua script cycles IDs
    "mixed":    (BENCHMARK_DIR / "wrk_mixed.lua",     "/items"),  # 30/35/15/10/10 mix in one wrk window
}
ALL_ENDPOINTS = list(ENDPOINT_CONFIGS.keys())

# Endpoints whose DB needs the 100K row seed (DELETE-style: each request
# destroys or walks a unique row, so we need enough rows to outlast the
# 30s wrk window across all wrk threads).
LARGE_SEED_ENDPOINTS = {"delete", "mixed"}

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

READINESS_TIMEOUT_S = 60       # RF11: generous timeout for multi-worker servers after heavy DB seeding on Pi
READINESS_POLL_S = 0.01        # 10 ms — fast cold-start measurement
STOP_GRACE_S = 5               # SIGTERM grace period before SIGKILL
RAM_POLL_INTERVAL_S = 0.1      # RF6: poll every 100 ms
CPU_POLL_INTERVAL_S = 0.1      # RF7
IDLE_SETTLE_S = 2.0            # Wait after readiness before sampling idle RSS (RQ1: ram_idle_mb)
THERMAL_ZONE = Path("/sys/class/thermal/thermal_zone0/temp")
# Cooldown is for throttling avoidance, not for returning to a cold idle.
# Pi 5 starts soft-throttling near 80°C; staying below ~70°C leaves a wide
# safety margin. Defaults tuned for a heat-soaked Pi with passive cooling.
# Override via env vars when the chassis has better airflow or worse ambient.
#   BENCH_COOLDOWN_TARGET_C   absolute ceiling in °C (default 65). Takes
#                             precedence over BENCH_THERMAL_DELTA_C when set.
#   BENCH_THERMAL_DELTA_C     fallback delta added to startup baseline °C
#                             when no absolute target is given (default 15).
#   BENCH_COOLDOWN_MAX_S      max seconds to wait per run before giving up
#                             and proceeding anyway (default 60).
#   BENCH_COOLDOWN_POLL_S     temperature poll interval during wait (default 5).
THERMAL_DELTA_C = float(os.environ.get("BENCH_THERMAL_DELTA_C", "15"))
COOLDOWN_TARGET_C = float(os.environ["BENCH_COOLDOWN_TARGET_C"]) \
    if "BENCH_COOLDOWN_TARGET_C" in os.environ else 65.0
COOLDOWN_POLL_S = float(os.environ.get("BENCH_COOLDOWN_POLL_S", "5"))
COOLDOWN_MAX_S = float(os.environ.get("BENCH_COOLDOWN_MAX_S", "60"))
SERVER_LOG_DIR = Path(
    os.environ.get("BENCH_SERVER_LOG_DIR")
    or (DATA_DIR / "bench-server-logs")
)  # Avoid /tmp by default — tmpfs ENOSPC on long runs with verbose servers.
HEAP_SNAPSHOT_DIR = DATA_DIR / "heap-snapshots"  # per-run memory time series (JSON)
HEAP_PROFILE_DIR = DATA_DIR / "heap-profiles"    # native heap dumps (pprof/tracemalloc/heapsnapshot/json)
CPU_GOVERNOR_PATH = Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")
PI_MODEL_PATH = Path("/proc/device-tree/model")
DROP_CACHES_PATH = Path("/proc/sys/vm/drop_caches")
IS_LINUX = platform.system() == "Linux"

# Number of seed rows for DELETE endpoint (enough to avoid 404 contamination).
# At ~2000 req/s × 30s = ~60K requests, 100K rows ensures all deletes are real.
DELETE_SEED_ROWS = 100_000
DEFAULT_SEED_ROWS = 1000

# Power sampling via Pi 5 onboard PMIC (vcgencmd pmic_read_adc).
# Enabled by default on Linux; disable with --no-power for non-Pi environments.
PMIC_SAMPLE_INTERVAL_S = 1.0   # sample every 1s during wrk window
# Rails that represent input/monitoring (not consumption); excluded from sum.
PMIC_EXCLUDED_RAIL_PREFIXES = ("EXT5V", "BATT")

# CSV column order. New columns are appended at the end of the existing
# schema so older analysis scripts that read by name stay backwards-compatible.
CSV_FIELDNAMES = [
    "run_id", "language", "endpoint", "run_number", "is_warmup",
    "rps", "p50_ms", "p75_ms", "p90_ms", "p99_ms", "errors",
    "ram_idle_mb", "ram_peak_mb", "cpu_avg_pct",
    "startup_s", "binary_size_bytes",
    "rps_per_mb",
    "avg_power_w", "energy_per_req_mj",
    "cpu_governor", "swap_mb", "pi_model", "kernel_version",
    "timestamp_utc",
    # --- Extensions for the May 2026 re-collection ---
    "connections",          # wrk -c value used for this run
    "cold_cache",           # "true" if drop_caches was issued before this run
    "pss_peak_kb",          # peak Pss summed across pgroup (from /proc/<pid>/smaps_rollup)
    "vm_data_peak_kb",      # peak VmData summed across pgroup (heap+stack anon proxy)
    "heap_snapshot_path",   # relative path to per-run memory JSON, or empty
]

ALL_LANGUAGES = ["go", "rust", "python", "nodejs", "dotnet"]

# python-1w is an alias for single-worker Python (appendix reference).
# It shares the same server code but uses --workers 1 instead of 4.
ALL_LANGUAGES_WITH_VARIANTS = ALL_LANGUAGES + ["python-1w"]

# ---------------------------------------------------------------------------
# Server configurations
# ---------------------------------------------------------------------------

def _server_configs(port: int) -> dict:
    """Return server config dict for each language."""
    venv_bin = SERVERS_DIR / "python" / ".venv" / "bin"
    return {
        "go": {
            "cmd": [str(SERVERS_DIR / "go" / "server")],
            "env": {"PORT": str(port), "DB_PATH": str(DATA_DIR / "benchmark.db")},
            "cwd": str(SERVERS_DIR / "go"),
            "binary": SERVERS_DIR / "go" / "server",
        },
        "rust": {
            "cmd": [str(SERVERS_DIR / "rust" / "target" / "release" / "server")],
            "env": {"PORT": str(port), "DB_PATH": str(DATA_DIR / "benchmark.db")},
            "cwd": str(SERVERS_DIR / "rust"),
            "binary": SERVERS_DIR / "rust" / "target" / "release" / "server",
        },
        "python": {
            "cmd": [
                str(venv_bin / "granian"),
                "--interface", "asgi",
                "main:app",
                "--host", "0.0.0.0",
                "--port", str(port),
                "--workers", "4",
            ],
            "env": {"PORT": str(port), "DB_PATH": str(DATA_DIR / "benchmark.db")},
            "cwd": str(SERVERS_DIR / "python"),
            "binary": venv_bin / "granian",
        },
        "python-1w": {
            "cmd": [
                str(venv_bin / "granian"),
                "--interface", "asgi",
                "main:app",
                "--host", "0.0.0.0",
                "--port", str(port),
                "--workers", "1",
            ],
            "env": {"PORT": str(port), "DB_PATH": str(DATA_DIR / "benchmark.db")},
            "cwd": str(SERVERS_DIR / "python"),
            "binary": venv_bin / "granian",
        },
        "nodejs": {
            "cmd": ["node", "server.js"],
            "env": {"PORT": str(port), "DB_PATH": str(DATA_DIR / "benchmark.db")},
            "cwd": str(SERVERS_DIR / "nodejs"),
            "binary": SERVERS_DIR / "nodejs" / "server.js",
        },
        "dotnet": {
            "cmd": [str(SERVERS_DIR / "dotnet" / "publish" / "Server")],
            "env": {
                "PORT": str(port),
                "DB_PATH": str(DATA_DIR / "benchmark.db"),
                "ASPNETCORE_ENVIRONMENT": "Production",
            },
            "cwd": str(SERVERS_DIR / "dotnet"),
            "binary": SERVERS_DIR / "dotnet" / "publish" / "Server",
        },
    }

# ---------------------------------------------------------------------------
# System info helpers
# ---------------------------------------------------------------------------

def _read_file_text(path: Path, default: str = "") -> str:
    try:
        return path.read_text().strip().rstrip("\x00")
    except (FileNotFoundError, PermissionError, OSError):
        return default


def get_cpu_governor() -> str:
    return _read_file_text(CPU_GOVERNOR_PATH, "unknown")


def get_pi_model() -> str:
    return _read_file_text(PI_MODEL_PATH, "unknown")


def get_kernel_version() -> str:
    try:
        return subprocess.check_output(["uname", "-r"], text=True).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"


def get_swap_mb() -> int:
    """Return MB of swap currently in use (SwapTotal - SwapFree)."""
    if not IS_LINUX:
        return 0
    try:
        meminfo = Path("/proc/meminfo").read_text()
        total = 0
        free = 0
        for line in meminfo.splitlines():
            if line.startswith("SwapTotal:"):
                total = int(line.split()[1])
            elif line.startswith("SwapFree:"):
                free = int(line.split()[1])
        return (total - free) // 1024
    except (FileNotFoundError, ValueError, OSError):
        return 0


def get_temperature_c() -> float:
    """Read CPU temperature in Celsius."""
    try:
        return int(_read_file_text(THERMAL_ZONE, "0")) / 1000.0
    except ValueError:
        return 0.0

# ---------------------------------------------------------------------------
# Process metrics
# ---------------------------------------------------------------------------

# Page size in kB for /proc/<pid>/statm RSS conversion.
_PAGE_SIZE_KB = os.sysconf("SC_PAGE_SIZE") // 1024 if IS_LINUX else 0


def _get_pgroup_pids(pid: int) -> list[int]:
    """Return all PIDs in the process tree rooted at *pid* (recursive).

    Servers like granian spawn child worker processes that do the real work.
    We need to aggregate RSS and CPU across the entire tree.
    """
    pids = [pid]
    frontier = [pid]
    while frontier:
        parent = frontier.pop()
        try:
            out = subprocess.check_output(
                ["pgrep", "-P", str(parent)], text=True, stderr=subprocess.DEVNULL,
            )
            for line in out.strip().splitlines():
                child = int(line.strip())
                pids.append(child)
                frontier.append(child)
        except (subprocess.CalledProcessError, ValueError, FileNotFoundError):
            pass
    return pids


def _read_proc_statm_rss_kb(pid: int) -> int:
    """Read RSS from /proc/<pid>/statm (field 1, in pages).

    Uses statm (single-line numeric format) instead of parsing VmRSS from
    /proc/<pid>/status, which can return truncated content on some
    kernel/Python combinations.
    """
    try:
        raw = open(f"/proc/{pid}/statm", "rb").read()
        resident_pages = int(raw.split()[1])
        return resident_pages * _PAGE_SIZE_KB
    except (FileNotFoundError, IndexError, ValueError, PermissionError):
        return 0


def _read_ps_rss_kb(pid: int) -> int:
    """Fallback: read RSS via ps (macOS/BSD compatible)."""
    try:
        out = subprocess.check_output(
            ["ps", "-o", "rss=", "-p", str(pid)], text=True, stderr=subprocess.DEVNULL
        )
        return int(out.strip())
    except (subprocess.CalledProcessError, ValueError, FileNotFoundError):
        return 0


def read_rss_kb(pid: int) -> int:
    """Sum RSS across the process and all its descendants."""
    if IS_LINUX:
        return sum(_read_proc_statm_rss_kb(p) for p in _get_pgroup_pids(pid))
    # macOS: aggregate parent + children via pgrep
    total = _read_ps_rss_kb(pid)
    try:
        out = subprocess.check_output(
            ["pgrep", "-P", str(pid)], text=True, stderr=subprocess.DEVNULL,
        )
        for line in out.strip().splitlines():
            total += _read_ps_rss_kb(int(line.strip()))
    except (subprocess.CalledProcessError, ValueError, FileNotFoundError):
        pass
    return total


def _read_proc_smaps_rollup_pss_kb(pid: int) -> int:
    """Read Pss (proportional set size) from /proc/<pid>/smaps_rollup, in kB.

    Pss is RSS adjusted for shared memory (each shared page is divided across
    the processes mapping it). For multi-worker servers (granian, .NET thread
    pool), Pss avoids double-counting shared code pages that RSS inflates.
    Returns 0 on any read error (file missing on older kernels, perm denied).
    """
    try:
        raw = open(f"/proc/{pid}/smaps_rollup", "rb").read().decode("ascii", "ignore")
    except (FileNotFoundError, PermissionError, OSError):
        return 0
    for line in raw.splitlines():
        if line.startswith("Pss:"):
            parts = line.split()
            if len(parts) >= 2:
                try:
                    return int(parts[1])
                except ValueError:
                    return 0
    return 0


def _read_proc_status_vm_data_kb(pid: int) -> int:
    """Read VmData from /proc/<pid>/status, in kB.

    VmData is the size of writable anonymous mappings (heap + writable BSS +
    stack-adjacent allocations). It excludes code/text pages, so it tracks
    application data allocations more cleanly than RSS, and is a reasonable
    cross-language heap proxy (Go heap, Rust allocator, V8 heap, CPython
    arenas, .NET GC heap all show up here).
    """
    try:
        raw = open(f"/proc/{pid}/status", "rb").read().decode("ascii", "ignore")
    except (FileNotFoundError, PermissionError, OSError):
        return 0
    for line in raw.splitlines():
        if line.startswith("VmData:"):
            parts = line.split()
            if len(parts) >= 2:
                try:
                    return int(parts[1])
                except ValueError:
                    return 0
    return 0


def read_pss_kb(pid: int) -> int:
    """Sum Pss across the process and all descendants. Linux only."""
    if not IS_LINUX:
        return 0
    return sum(_read_proc_smaps_rollup_pss_kb(p) for p in _get_pgroup_pids(pid))


def read_vm_data_kb(pid: int) -> int:
    """Sum VmData across the process and all descendants. Linux only."""
    if not IS_LINUX:
        return 0
    return sum(_read_proc_status_vm_data_kb(p) for p in _get_pgroup_pids(pid))


# ---------------------------------------------------------------------------
# Page cache flush (cold-cache startup measurement)
# ---------------------------------------------------------------------------

def drop_page_caches() -> bool:
    """Sync filesystems and flush the page cache. Requires sudo (NOPASSWD or pre-auth).

    Returns True on success, False otherwise. Safe to call on macOS (no-op).
    Used to make startup_s reflect cold-cache disk reads for shared libraries
    and binary code pages, instead of the warm-cache best case.
    """
    if not IS_LINUX:
        return False
    try:
        subprocess.run(["sync"], check=True, timeout=5)
        # tee needs sudo because /proc/sys/vm/drop_caches is root-owned.
        subprocess.run(
            ["sudo", "-n", "tee", str(DROP_CACHES_PATH)],
            input=b"3\n", check=True, timeout=5,
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
        return True
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError) as exc:
        print(
            f"  [warn] drop_caches failed ({exc}); leaving page cache intact",
            file=sys.stderr, flush=True,
        )
        return False


# ---------------------------------------------------------------------------
# Power sampling via onboard PMIC (RQ4)
# ---------------------------------------------------------------------------

# Regex to parse `vcgencmd pmic_read_adc` lines such as:
#   VDD_CORE_A current(7)=1.08946000A
#   VDD_CORE_V volt(15)=0.89154980V
_PMIC_LINE_RE = re.compile(
    r"^\s*(?P<rail>[A-Z0-9_]+?)_(?P<kind>[AV])\s+"
    r"(?:current|volt)\(\d+\)=(?P<value>-?\d+(?:\.\d+)?)[AV]\s*$"
)


class PmicPowerReader:
    """
    Reads total SoC power from the Raspberry Pi 5 onboard PMIC (DA9091)
    via `vcgencmd pmic_read_adc`. This is the official Raspberry Pi
    diagnostic interface documented by the Foundation.

    Total power is computed as the sum of per-rail current * voltage for
    all consumption rails. Input/monitoring rails (EXT5V, BATT) are
    excluded since they are not energy-consuming loads of the SoC.

    Enabled by default on Linux. Disabled automatically on macOS or when
    `vcgencmd` is unavailable.
    """

    def __init__(self, enabled: bool = True):
        self._enabled = enabled and IS_LINUX and self._vcgencmd_available()
        if enabled and not self._enabled:
            print(
                "[info] PMIC power sampling disabled (vcgencmd not available).",
                flush=True,
            )
        elif self._enabled:
            print(
                "[info] PMIC power sampling enabled (vcgencmd pmic_read_adc).",
                flush=True,
            )

    @staticmethod
    def _vcgencmd_available() -> bool:
        try:
            subprocess.run(
                ["vcgencmd", "pmic_read_adc"],
                capture_output=True, text=True, check=True, timeout=2,
            )
            return True
        except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
            return False

    @property
    def enabled(self) -> bool:
        return self._enabled

    def read_watts(self) -> float:
        """Return current total SoC power in Watts. 0.0 if unavailable."""
        if not self._enabled:
            return 0.0
        try:
            out = subprocess.run(
                ["vcgencmd", "pmic_read_adc"],
                capture_output=True, text=True, check=True, timeout=2,
            ).stdout
        except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
            return 0.0
        return self._compute_watts(out)

    @staticmethod
    def _compute_watts(output: str) -> float:
        currents: dict[str, float] = {}
        voltages: dict[str, float] = {}
        for line in output.splitlines():
            m = _PMIC_LINE_RE.match(line)
            if not m:
                continue
            rail = m.group("rail")
            kind = m.group("kind")
            value = float(m.group("value"))
            if any(rail.startswith(pfx) for pfx in PMIC_EXCLUDED_RAIL_PREFIXES):
                continue
            if kind == "A":
                currents[rail] = value
            else:
                voltages[rail] = value
        total = 0.0
        for rail, amps in currents.items():
            volts = voltages.get(rail)
            if volts is None:
                continue
            total += amps * volts
        return total

    def close(self) -> None:  # symmetry with previous interface
        pass


class _PowerSampler:
    """Background thread that samples PMIC power at regular intervals during the wrk window."""

    def __init__(self, reader: PmicPowerReader):
        self._reader = reader
        self._samples: list[float] = []
        self._stop = threading.Event()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=STOP_GRACE_S)

    def _run(self) -> None:
        while not self._stop.is_set():
            w = self._reader.read_watts()
            # Record every sample (including 0.0) when sampler is enabled,
            # so the average reflects the full wrk window without upward bias.
            self._samples.append(w)
            self._stop.wait(PMIC_SAMPLE_INTERVAL_S)

    @property
    def avg_watts(self) -> float:
        if len(self._samples) <= 2:
            return sum(self._samples) / len(self._samples) if self._samples else 0.0
        # Discard first and last samples (pre-wrk idle and post-wrk idle)
        trimmed = self._samples[1:-1]
        return sum(trimmed) / len(trimmed)


# CPU usage via /proc/<pid>/stat (Linux) or ps (macOS)
class _CpuSampler:
    """Samples CPU usage for a PID and all its direct children."""

    def __init__(self, pid: int):
        self.pid = pid
        self._prev_proc: tuple[int, int] | None = None   # (utime+stime, total_cpu)
        self._prev_total: int = 0

    @staticmethod
    def _proc_jiffies(pid: int) -> int:
        """Return utime+stime for a single PID, or 0 on error."""
        try:
            raw = open(f"/proc/{pid}/stat", "rb").read().decode("ascii")
            tail = raw[raw.rfind(")") + 2:].split()
            return int(tail[11]) + int(tail[12])
        except (FileNotFoundError, IndexError, ValueError):
            return 0

    def _read_proc_stat(self) -> tuple[int, int] | None:
        """Returns (proc_jiffies, total_jiffies) or None on error.

        Sums jiffies across the process and all direct children so that
        multi-process servers (e.g. granian workers) are measured correctly.
        """
        pids = _get_pgroup_pids(self.pid)
        proc_jiffies = sum(self._proc_jiffies(p) for p in pids)
        try:
            cpu_raw = open("/proc/stat", "rb").read().decode("ascii")
            cpu_fields = cpu_raw.splitlines()[0].split()[1:]
            total_jiffies = sum(int(x) for x in cpu_fields)
        except (FileNotFoundError, ValueError, IndexError):
            return None
        return proc_jiffies, total_jiffies

    def sample_pct(self) -> float | None:
        """Return CPU usage % since last sample. None on error/first call.

        Note: percentage is relative to total system CPU time across all cores.
        A single-core-saturated process on a 4-core Pi 5 reads as ~25%.
        """
        if IS_LINUX:
            reading = self._read_proc_stat()
            if reading is None:
                return None
            proc, total = reading
            if self._prev_proc is None:
                self._prev_proc = (proc, total)
                return None
            d_proc = max(0, proc - self._prev_proc[0])
            d_total = total - self._prev_proc[1]
            self._prev_proc = (proc, total)
            if d_total <= 0:
                return None
            return min(100.0 * d_proc / d_total, 100.0)
        else:
            try:
                out = subprocess.check_output(
                    ["ps", "-o", "%cpu=", "-p", str(self.pid)],
                    text=True, stderr=subprocess.DEVNULL,
                )
                return float(out.strip())
            except (subprocess.CalledProcessError, ValueError, FileNotFoundError):
                return None

# ---------------------------------------------------------------------------
# RAM/CPU poller (background thread during wrk)
# ---------------------------------------------------------------------------

class _MetricsPoller:
    """Background thread that polls RAM and CPU during the wrk window.

    Captures peak RSS, peak Pss (Linux only), peak VmData (Linux only),
    and average CPU. If *snapshot_path* is set, also dumps a full per-sample
    time series to that JSON file when stopped, for offline heap analysis.
    """

    def __init__(self, pid: int, snapshot_path: Path | None = None):
        self.pid = pid
        self.peak_rss_kb: int = 0
        self.peak_pss_kb: int = 0
        self.peak_vm_data_kb: int = 0
        self.cpu_samples: list[float] = []
        self._snapshot_path = snapshot_path
        self._series: list[dict] = []
        self._t0 = time.monotonic()
        self._stop = threading.Event()
        self._sampler = _CpuSampler(pid)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=STOP_GRACE_S)
        if self._snapshot_path is not None and self._series:
            try:
                import json as _json
                self._snapshot_path.parent.mkdir(parents=True, exist_ok=True)
                self._snapshot_path.write_text(_json.dumps(self._series))
            except OSError as exc:
                print(
                    f"  [warn] failed to write memory snapshot {self._snapshot_path}: {exc}",
                    file=sys.stderr, flush=True,
                )

    def _run(self) -> None:
        while not self._stop.is_set():
            rss = read_rss_kb(self.pid)
            pss = read_pss_kb(self.pid) if IS_LINUX else 0
            vm_data = read_vm_data_kb(self.pid) if IS_LINUX else 0
            if rss > self.peak_rss_kb:
                self.peak_rss_kb = rss
            if pss > self.peak_pss_kb:
                self.peak_pss_kb = pss
            if vm_data > self.peak_vm_data_kb:
                self.peak_vm_data_kb = vm_data
            cpu = self._sampler.sample_pct()
            if cpu is not None:
                # Keep all valid samples (including 0.0) to avoid upward bias.
                self.cpu_samples.append(cpu)
            if self._snapshot_path is not None:
                self._series.append({
                    "t": round(time.monotonic() - self._t0, 3),
                    "rss_kb": rss,
                    "pss_kb": pss,
                    "vm_data_kb": vm_data,
                    "cpu_pct": cpu if cpu is not None else 0.0,
                })
            self._stop.wait(RAM_POLL_INTERVAL_S)

    @property
    def ram_peak_mb(self) -> float:
        return self.peak_rss_kb / 1024.0

    @property
    def cpu_avg_pct(self) -> float:
        if not self.cpu_samples:
            return 0.0
        return sum(self.cpu_samples) / len(self.cpu_samples)

# ---------------------------------------------------------------------------
# Server lifecycle
# ---------------------------------------------------------------------------

def _check_binary(config: dict, language: str) -> None:
    """Exit non-zero if binary is missing or not executable. (RF11 / AC5)"""
    binary: Path = config["binary"]
    if not binary.exists():
        print(f"[ERROR] Binary not found for '{language}': {binary}", file=sys.stderr)
        sys.exit(1)
    # nodejs/python entrypoints are scripts launched via interpreter; skip +x check.
    if language in ("go", "rust", "dotnet") and not os.access(binary, os.X_OK):
        print(
            f"[ERROR] Binary not executable for '{language}': {binary} "
            f"(run: chmod +x {binary})",
            file=sys.stderr,
        )
        sys.exit(1)


def _tcp_ready(host: str, port: int, timeout_s: float = 0.05) -> bool:
    """Return True if a TCP connection to (host, port) succeeds quickly."""
    try:
        with socket.create_connection((host, port), timeout=timeout_s):
            return True
    except (OSError, socket.timeout):
        return False


def _http_get_ok(host: str, port: int, path: str, timeout_s: float = 1.0) -> bool:
    """Minimal HTTP GET; True if a 2xx response is received."""
    try:
        with socket.create_connection((host, port), timeout=timeout_s) as s:
            s.settimeout(timeout_s)
            req = (
                f"GET {path} HTTP/1.0\r\nHost: {host}\r\n"
                "Connection: close\r\n\r\n"
            ).encode()
            s.sendall(req)
            buf = b""
            while len(buf) < 64:
                chunk = s.recv(64 - len(buf))
                if not chunk:
                    break
                buf += chunk
            return buf.startswith(b"HTTP/1.") and b" 2" in buf[:14]
    except (OSError, socket.timeout):
        return False


def _kill_port_holder(port: int) -> None:
    """Kill any process listening on the given port (orphan cleanup).

    After a Ctrl+C or crash, a server from a previous run may still hold the
    port.  If we don't kill it, the new server dies on bind, but the readiness
    check passes (answered by the orphan), and we read /proc/<dead-pid>/statm
    which returns all zeros.
    """
    if not IS_LINUX:
        return
    try:
        out = subprocess.check_output(
            ["ss", "-tlnp", "sport", "=", f":{port}"],
            text=True, stderr=subprocess.DEVNULL,
        )
        for line in out.splitlines():
            # e.g.  users:(("server",pid=12345,fd=6))
            m = re.search(r"pid=(\d+)", line)
            if m:
                orphan_pid = int(m.group(1))
                print(f"  [cleanup] killing orphan pid={orphan_pid} on port {port}", flush=True)
                try:
                    os.kill(orphan_pid, signal.SIGKILL)
                    os.waitpid(orphan_pid, os.WNOHANG)
                except (ProcessLookupError, PermissionError, ChildProcessError):
                    pass
                time.sleep(0.3)
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass


def start_server(
    config: dict, language: str, port: int
) -> tuple["subprocess.Popen[bytes]", float, Path]:
    """
    Start the server and wait for readiness.
    Returns (process, startup_seconds, stderr_log_path).
    Exits non-zero if server not ready within READINESS_TIMEOUT_S. (RF11)
    """
    # Kill any orphan still holding the port from a previous interrupted run.
    _kill_port_holder(port)

    env = {**os.environ, **config.get("env", {})}
    cwd = config.get("cwd")

    SERVER_LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = SERVER_LOG_DIR / f"{language}-{int(time.time())}-{os.getpid()}.log"
    log_fh = open(log_path, "wb")

    t_start = time.monotonic()
    try:
        proc = subprocess.Popen(
            config["cmd"],
            env=env,
            cwd=cwd,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,  # puts server + children in own process group
        )
    except OSError as exc:
        log_fh.close()
        print(
            f"[ERROR] Failed to start '{language}' server: {exc}",
            file=sys.stderr,
        )
        sys.exit(1)

    deadline = time.monotonic() + READINESS_TIMEOUT_S
    host = "127.0.0.1"

    while time.monotonic() < deadline:
        # Check process health FIRST: if the server died (e.g. port conflict
        # with an orphan from a previous run), we must not accept a readiness
        # probe answered by that stale process.
        if proc.poll() is not None:
            log_fh.flush()
            print(
                f"[ERROR] '{language}' server exited early (code {proc.returncode}). "
                f"See {log_path}",
                file=sys.stderr,
            )
            sys.exit(1)
        if _tcp_ready(host, port) and _http_get_ok(host, port, "/items/1"):
            startup_s = time.monotonic() - t_start
            log_fh.close()
            return proc, startup_s, log_path
        time.sleep(READINESS_POLL_S)

    proc.kill()
    proc.wait()
    log_fh.close()
    print(
        f"[ERROR] '{language}' server did not respond within {READINESS_TIMEOUT_S}s. "
        f"See {log_path}",
        file=sys.stderr,
    )
    sys.exit(1)


def stop_server(proc: "subprocess.Popen[bytes]") -> None:
    """Send SIGTERM to the entire process group, then SIGKILL if needed. (RF12 / AC10)

    Servers like granian spawn child worker processes. Killing only the parent
    leaves children alive holding the SQLite lock, causing 'database is locked'
    on the next seeding step. Sending signals to the process group ensures all
    children are terminated before setup_db runs.
    """
    if proc.poll() is not None:
        _wait_db_unlocked()
        return
    try:
        pgid = os.getpgid(proc.pid)
        os.killpg(pgid, signal.SIGTERM)
        proc.wait(timeout=STOP_GRACE_S)
    except (ProcessLookupError, PermissionError):
        pass
    except subprocess.TimeoutExpired:
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        proc.wait()
    _wait_db_unlocked()


def _wait_db_unlocked(timeout_s: float = 5.0) -> None:
    """Poll the benchmark DB file until no process holds an exclusive lock.

    Even after SIGTERM/SIGKILL on the server's process group, child workers
    (e.g. granian) may take a short moment to flush and release file locks.
    We attempt a quick BEGIN IMMEDIATE on the database; success means no
    writer holds the lock, so the next setup_db.py call will not collide.
    """
    import sqlite3 as _sqlite3
    db_path = DATA_DIR / "benchmark.db"
    if not db_path.exists():
        return
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            con = _sqlite3.connect(str(db_path), timeout=0.5)
            try:
                con.execute("BEGIN IMMEDIATE")
                con.rollback()
                return
            finally:
                con.close()
        except _sqlite3.OperationalError:
            time.sleep(0.1)
    print(
        f"  [warn] DB still locked after {timeout_s:.0f}s ({db_path}); "
        "next reseed_db() may fail.",
        file=sys.stderr, flush=True,
    )

# ---------------------------------------------------------------------------
# Thermal cooldown (RF4)
# ---------------------------------------------------------------------------

def thermal_cooldown(baseline_c: float) -> None:
    """Block until CPU temperature drops below an absolute or relative ceiling.

    Threshold resolution (in order):
      1. COOLDOWN_TARGET_C if explicitly set (absolute °C ceiling).
      2. Otherwise baseline_c + THERMAL_DELTA_C (delta over startup baseline).

    The intent is to avoid soft-throttling (Pi 5 starts near 80°C), NOT to
    return to a cold idle. Once the chassis is heat-soaked it will never go
    back to the startup baseline, so a strict baseline+small-delta target
    just burns COOLDOWN_MAX_S on every run. Use an absolute target (e.g. 65°C)
    when the Pi is in a warm environment.

    Bounded by COOLDOWN_MAX_S to prevent indefinite stalls.
    """
    if not IS_LINUX:
        return
    relative_threshold = baseline_c + THERMAL_DELTA_C
    threshold = max(COOLDOWN_TARGET_C, relative_threshold) \
        if COOLDOWN_TARGET_C > 0 else relative_threshold
    deadline = time.monotonic() + COOLDOWN_MAX_S
    while time.monotonic() < deadline:
        current = get_temperature_c()
        if current <= threshold:
            return
        print(
            f"  [cooldown] {current:.1f}°C > {threshold:.1f}°C - waiting {COOLDOWN_POLL_S:.0f}s...",
            flush=True,
        )
        time.sleep(COOLDOWN_POLL_S)
    print(
        f"  [cooldown] WARNING: did not reach {threshold:.1f}°C within {COOLDOWN_MAX_S:.0f}s; "
        f"continuing anyway (current={get_temperature_c():.1f}°C)",
        flush=True,
    )

# ---------------------------------------------------------------------------
# wrk integration (RF5)
# ---------------------------------------------------------------------------

_WRK_THREADS = 4
_WRK_CONNECTIONS = 30
_WRK_DURATION = "30s"

# Remote wrk configuration (set via --remote-wrk wait)
_REMOTE_WRK_MODE: str | None = None       # "wait" = file-based coordination
# Signal files used for Pi <-> Mac coordination (--remote-wrk wait)
_WRK_REQUEST_FILE = Path("/tmp/bench_wrk_request.json")
_WRK_RESULT_FILE = Path("/tmp/bench_wrk_result.txt")
_WRK_WAIT_POLL_S = 0.5
_WRK_WAIT_TIMEOUT_S = 180  # 3 min max wait for wrk result


class WrkError(RuntimeError):
    """Raised when wrk fails or its output cannot be parsed.

    The harness treats this as fatal for the current run; the row is
    NOT written to the CSV to avoid contaminating the dataset with zeros.
    """


def _parse_wrk_output(output: str) -> dict:
    """
    Parse wrk -L stdout.
    Returns rps, p50_ms, p75_ms, p90_ms, p99_ms, errors, requests, duration_s.
    Raises WrkError if Requests/sec line is missing (indicates wrk failure).
    """
    result = {
        "rps": 0.0, "p50_ms": 0.0, "p75_ms": 0.0, "p90_ms": 0.0, "p99_ms": 0.0,
        "errors": 0, "requests": 0, "duration_s": 0.0,
    }

    m = re.search(r"Requests/sec:\s+([\d.]+)", output)
    if not m:
        raise WrkError("wrk output missing 'Requests/sec' line")
    result["rps"] = float(m.group(1))

    # "  123456 requests in 30.01s, 12.34MB read"
    m = re.search(r"(\d+)\s+requests in\s+([\d.]+)([smh])", output)
    if m:
        n = int(m.group(1))
        dur = float(m.group(2))
        unit = m.group(3)
        if unit == "m":
            dur *= 60.0
        elif unit == "h":
            dur *= 3600.0
        result["requests"] = n
        result["duration_s"] = dur

    # wrk -L percentile table: "  50.000%   1.23ms" or "  50.000%   1.23s"
    for m in re.finditer(r"\s+([\d.]+)%\s+([\d.]+)(ms|s|us)", output):
        pct = float(m.group(1))
        val = float(m.group(2))
        unit = m.group(3)
        ms = val / 1000.0 if unit == "us" else val * 1000.0 if unit == "s" else val
        if abs(pct - 50.0) < 0.5 and result["p50_ms"] == 0.0:
            result["p50_ms"] = ms
        elif abs(pct - 75.0) < 0.5 and result["p75_ms"] == 0.0:
            result["p75_ms"] = ms
        elif abs(pct - 90.0) < 0.5 and result["p90_ms"] == 0.0:
            result["p90_ms"] = ms
        elif abs(pct - 99.0) < 0.5 and result["p99_ms"] == 0.0:
            result["p99_ms"] = ms

    # Non-2xx or socket errors
    m = re.search(r"Non-2xx or 3xx responses:\s+(\d+)", output)
    if m:
        result["errors"] += int(m.group(1))
    m = re.search(r"Socket errors: connect (\d+), read (\d+), write (\d+), timeout (\d+)", output)
    if m:
        result["errors"] += sum(int(x) for x in m.groups())

    return result


def run_wrk(port: int, endpoint: str = "post", connections: int | None = None) -> dict:
    """Run wrk and return parsed metrics. Raises WrkError on failure.

    If --remote-wrk wait is configured, writes a request file and waits
    for the Mac-side wrk_runner.py to deliver results.
    Otherwise, wrk runs co-located on the Pi.
    """
    c = connections if connections is not None else _WRK_CONNECTIONS
    if _REMOTE_WRK_MODE == "wait":
        return _run_wrk_wait(port, endpoint, c)
    return _run_wrk_local(port, endpoint, c)


def _run_wrk_local(port: int, endpoint: str, connections: int) -> dict:
    """Run wrk co-located on the Pi."""
    lua_script, url_path = ENDPOINT_CONFIGS[endpoint]
    url = f"http://127.0.0.1:{port}{url_path}"
    cmd = [
        "wrk",
        f"-t{_WRK_THREADS}",
        f"-c{connections}",
        f"-d{_WRK_DURATION}",
        "-T30s",
        "-L",
        "-s", str(lua_script),
        url,
    ]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired as exc:
        raise WrkError("wrk timed out") from exc
    except FileNotFoundError as exc:
        raise WrkError("wrk not found - install with: sudo apt install wrk") from exc
    if out.returncode != 0:
        raise WrkError(
            f"wrk exited with code {out.returncode}: {out.stderr.strip()[:200]}"
        )
    return _parse_wrk_output(out.stdout)


def _run_wrk_wait(port: int, endpoint: str, connections: int) -> dict:
    """Wait for external wrk_runner.py (on the Mac) to deliver results.

    Protocol:
    1. Pi writes /tmp/bench_wrk_request.json with port and wrk params.
    2. Mac-side wrk_runner.py polls for this file via SSH, runs wrk, and
       writes wrk stdout to /tmp/bench_wrk_result.txt on the Pi.
    3. Pi reads the result, deletes both files, and parses the output.
    """
    import json as _json

    # Clean up any stale files
    _WRK_RESULT_FILE.unlink(missing_ok=True)

    # Write request
    lua_script, url_path = ENDPOINT_CONFIGS[endpoint]
    request = {
        "port": port,
        "threads": _WRK_THREADS,
        "connections": connections,
        "duration": _WRK_DURATION,
        "endpoint": endpoint,
        "lua_script": lua_script.name,
        "url_path": url_path,
    }
    tmp = _WRK_REQUEST_FILE.with_suffix(".tmp")
    tmp.write_text(_json.dumps(request))
    os.rename(tmp, _WRK_REQUEST_FILE)

    # Wait for result
    deadline = time.monotonic() + _WRK_WAIT_TIMEOUT_S
    while time.monotonic() < deadline:
        if _WRK_RESULT_FILE.exists():
            output = _WRK_RESULT_FILE.read_text()
            # Guard against reading a partially-written file (the writer
            # uses atomic rename, but belt-and-suspenders).
            if not output.strip():
                time.sleep(_WRK_WAIT_POLL_S)
                continue
            _WRK_REQUEST_FILE.unlink(missing_ok=True)
            _WRK_RESULT_FILE.unlink(missing_ok=True)
            if output.startswith("ERROR:"):
                raise WrkError(f"remote wrk failed: {output}")
            return _parse_wrk_output(output)
        time.sleep(_WRK_WAIT_POLL_S)

    _WRK_REQUEST_FILE.unlink(missing_ok=True)
    raise WrkError(
        f"Timed out waiting for wrk result after {_WRK_WAIT_TIMEOUT_S}s. "
        "Is wrk_runner.py running on the Mac?"
    )

# ---------------------------------------------------------------------------
# Binary size (RF9)
# ---------------------------------------------------------------------------

def get_binary_size_bytes(config: dict) -> int:
    binary: Path = config["binary"]
    try:
        return binary.stat().st_size
    except (FileNotFoundError, OSError):
        return 0

# ---------------------------------------------------------------------------
# Database re-seed (RF2)
# ---------------------------------------------------------------------------

def reseed_db(endpoint: str = "post") -> bool:
    """Re-seed the benchmark DB. Returns True on success, False on failure.

    Non-fatal: a failure here (e.g. 'database is locked' that persists past
    all retries) skips the current run rather than killing the whole session.
    The skipped run produces no CSV row.

    For DELETE and MIXED endpoints, seeds 100K rows to ensure all requests
    within the 30s wrk window hit real rows (avoids 404 contamination).
    """
    rows = DELETE_SEED_ROWS if endpoint in LARGE_SEED_ENDPOINTS else DEFAULT_SEED_ROWS
    result = subprocess.run(
        [sys.executable, str(SETUP_DB_SCRIPT), "--rows", str(rows)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print(
            f"[WARN] setup_db.py failed (returncode={result.returncode}); "
            f"skipping this run.\n{result.stderr.strip()[:500]}",
            file=sys.stderr, flush=True,
        )
        return False
    return True

# ---------------------------------------------------------------------------
# CSV output (RF10)
# ---------------------------------------------------------------------------

def ensure_csv(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with open(path, "w", newline="") as f:
            csv.DictWriter(f, fieldnames=CSV_FIELDNAMES).writeheader()
        print(f"[info] Created {path}", flush=True)


def append_row(path: Path, row: dict) -> None:
    with open(path, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDNAMES, extrasaction="ignore")
        writer.writerow({k: row.get(k, "") for k in CSV_FIELDNAMES})

# ---------------------------------------------------------------------------
# Single run (one language, one run_number)
# ---------------------------------------------------------------------------

def execute_run(
    language: str,
    config: dict,
    run_number: int,
    is_warmup: bool,
    port: int,
    output_csv: Path,
    system_info: dict,
    endpoint: str = "post",
    power_reader: "PmicPowerReader | None" = None,
    connections: int = 30,
    cold_cache: bool = False,
    heap_snapshot: bool = False,
) -> None:
    """Execute one benchmark run and append result to CSV."""
    run_id = str(uuid.uuid4())
    timestamp_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    label = "warmup" if is_warmup else f"run {run_number}"

    # Optional cold-cache pre-flight: flush page cache BEFORE seeding + start
    # so that both DB pages and shared-library pages are read from disk.
    actually_cold = False
    if cold_cache and not is_warmup:
        actually_cold = drop_page_caches()

    print(f"  [{language}/{endpoint}] {label} — seeding DB...", flush=True)
    if not reseed_db(endpoint=endpoint):
        return

    print(f"  [{language}/{endpoint}] {label} - starting server...", flush=True)
    proc, startup_s, log_path = start_server(config, language, port)
    pid = proc.pid
    print(f"  [{language}/{endpoint}] {label} - ready in {startup_s:.3f}s (pid={pid})", flush=True)

    binary_size_bytes = get_binary_size_bytes(config)

    # RAM idle: RSS after server is ready but before any benchmark traffic (RQ1).
    # IDLE_SETTLE_S allows the runtime to finish lazy initialization (GC, JIT, etc.).
    time.sleep(IDLE_SETTLE_S)
    ram_idle_mb = read_rss_kb(pid) / 1024.0
    print(f"  [{language}/{endpoint}] {label} - idle RAM={ram_idle_mb:.1f}MB", flush=True)

    # Optional per-run memory time series for offline heap analysis
    snapshot_path: Path | None = None
    snapshot_rel = ""
    if heap_snapshot and not is_warmup:
        snapshot_path = HEAP_SNAPSHOT_DIR / f"{language}_{endpoint}_c{connections}_{run_id}.json"
        try:
            snapshot_rel = str(snapshot_path.relative_to(REPO_ROOT))
        except ValueError:
            snapshot_rel = str(snapshot_path)

    # Start metrics poller and optional power sampler
    poller = _MetricsPoller(pid, snapshot_path=snapshot_path)
    poller.start()

    power_sampler: _PowerSampler | None = None
    if power_reader is not None and power_reader.enabled:
        power_sampler = _PowerSampler(power_reader)
        power_sampler.start()

    # Run wrk
    print(f"  [{language}/{endpoint}] {label} - running wrk (c={connections})...", flush=True)
    try:
        wrk = run_wrk(port, endpoint, connections=connections)
    except WrkError as exc:
        poller.stop()
        if power_sampler is not None:
            power_sampler.stop()
        stop_server(proc)
        print(
            f"  [{language}/{endpoint}] {label} - FAILED: {exc}. "
            f"Row skipped. Server log: {log_path}",
            file=sys.stderr, flush=True,
        )
        return

    # Stop pollers
    poller.stop()
    if power_sampler is not None:
        power_sampler.stop()

    ram_peak_mb = poller.ram_peak_mb
    cpu_avg_pct = poller.cpu_avg_pct
    avg_power_w = power_sampler.avg_watts if power_sampler is not None else 0.0

    _power_str = f" power={avg_power_w:.2f}W" if avg_power_w > 0 else ""
    _pss_str = f" pss={poller.peak_pss_kb/1024.0:.1f}MB" if poller.peak_pss_kb else ""
    print(
        f"  [{language}/{endpoint}] {label} - "
        f"rps={wrk['rps']:.0f} p50={wrk['p50_ms']:.1f}ms p99={wrk['p99_ms']:.1f}ms "
        f"RAM={ram_peak_mb:.1f}MB{_pss_str} CPU={cpu_avg_pct:.1f}%{_power_str}",
        flush=True,
    )

    # Stop server (RF12)
    stop_server(proc)

    # Derived metrics — use wrk-reported requests/duration (more accurate than rps*nominal_dur)
    rps_per_mb = wrk["rps"] / ram_peak_mb if ram_peak_mb > 0 else 0.0
    actual_dur_s = wrk["duration_s"] or float(_WRK_DURATION.rstrip("s"))
    n_requests = wrk["requests"] or (wrk["rps"] * actual_dur_s)
    energy_per_req_mj = (
        (avg_power_w * actual_dur_s / n_requests) * 1000.0
        if avg_power_w > 0 and n_requests > 0
        else 0.0
    )

    row = {
        "run_id": run_id,
        "language": language,
        "endpoint": endpoint,
        "run_number": run_number,
        "is_warmup": str(is_warmup).lower(),
        "rps": round(wrk["rps"], 2),
        "p50_ms": round(wrk["p50_ms"], 3),
        "p75_ms": round(wrk["p75_ms"], 3),
        "p90_ms": round(wrk["p90_ms"], 3),
        "p99_ms": round(wrk["p99_ms"], 3),
        "errors": wrk["errors"],
        "ram_idle_mb": round(ram_idle_mb, 2),
        "ram_peak_mb": round(ram_peak_mb, 2),
        "cpu_avg_pct": round(cpu_avg_pct, 2),
        "startup_s": round(startup_s, 4),
        "binary_size_bytes": binary_size_bytes,
        "rps_per_mb": round(rps_per_mb, 4),
        "avg_power_w": round(avg_power_w, 3),
        "energy_per_req_mj": round(energy_per_req_mj, 4),
        **system_info,
        "timestamp_utc": timestamp_utc,
        "connections": connections,
        "cold_cache": str(actually_cold).lower(),
        "pss_peak_kb": poller.peak_pss_kb,
        "vm_data_peak_kb": poller.peak_vm_data_kb,
        "heap_snapshot_path": snapshot_rel,
    }

    append_row(output_csv, row)

# ---------------------------------------------------------------------------
# Main orchestration
# ---------------------------------------------------------------------------

def build_run_plan(
    languages: list[str],
    endpoints: list[str],
    connections_list: list[int],
    runs: int,
    warmup: int,
    seed: int,
) -> list[tuple[str, str, int, int, bool]]:
    """
    Returns list of (language, endpoint, connections, run_number, is_warmup).
    Warmup runs come first (run_number 1..warmup, is_warmup=True).
    Measured runs (run_number 1..runs, is_warmup=False) are randomized
    across languages, endpoints, and connection levels to reduce position
    bias (RF3).

    The shuffle uses a deterministic seed for reproducibility of the
    replication package; the chosen seed is logged by run_all().
    """
    plan: list[tuple[str, str, int, int, bool]] = []

    # Warmup first for each (language, endpoint, connections) cell (not shuffled).
    for lang in languages:
        for ep in endpoints:
            for c in connections_list:
                for i in range(1, warmup + 1):
                    plan.append((lang, ep, c, i, True))

    # Measured runs shuffled with a seeded RNG
    measured: list[tuple[str, str, int, int, bool]] = []
    for lang in languages:
        for ep in endpoints:
            for c in connections_list:
                for i in range(1, runs + 1):
                    measured.append((lang, ep, c, i, False))
    rng = random.Random(seed)
    rng.shuffle(measured)
    plan.extend(measured)

    return plan


def run_heap_profile_phase(args: argparse.Namespace) -> None:
    """
    Dedicated heap-profiling phase. NOT part of the measured RPS/RAM CSV.

    For each requested language:
      1. Start the server with PROFILE_HEAP=1 and HEAP_PROFILE_DIR=data/heap-profiles
         (so each server writes its native heap artifact to a predictable place).
      2. Drive a short workload against the `mixed` endpoint with wrk so the
         server has actually allocated through the steady-state paths.
      3. Hit GET /debug/heap to trigger the dump.
      4. Stop the server.

    Artifacts:
      Go:      go-<pid>-<ts>.pprof          (go tool pprof)
      Python:  python-<pid>-<ts>.tracemalloc (tracemalloc.Snapshot.load)
      Node.js: nodejs-<pid>-<ts>.heapsnapshot (Chrome DevTools)
      .NET:    dotnet-<pid>-<ts>.json        (GC.GetGCMemoryInfo dump)
      Rust:    rust-<pid>-<ts>.json          (/proc/self/status memory fields)

    Rust caveat: stdlib has no heap profiler. The JSON dump only contains
    process-level memory counters identical to what the harness already
    collects. Reviewers wanting allocator-level detail must rebuild Rust
    with jemalloc-ctl or dhat, which changes every benchmark number and
    therefore cannot be enabled in measured runs.
    """
    HEAP_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    languages: list[str] = [l.strip() for l in args.languages.split(",") if l.strip()]
    configs = _server_configs(args.port)

    for lang in languages:
        if lang not in configs:
            print(f"[heap-profile] skip unknown language {lang!r}", flush=True)
            continue
        cfg = dict(configs[lang])
        cfg_env = dict(cfg.get("env", {}))
        cfg_env["PROFILE_HEAP"] = "1"
        cfg_env["HEAP_PROFILE_DIR"] = str(HEAP_PROFILE_DIR)
        cfg["env"] = cfg_env

        print(f"\n[heap-profile] starting {lang} with PROFILE_HEAP=1", flush=True)
        try:
            proc, _startup_s, log_path = start_server(cfg, lang, args.port)
        except SystemExit:
            print(f"[heap-profile] {lang}: server failed to start (see {log_path if 'log_path' in locals() else 'logs'})", flush=True)
            continue

        try:
            # Quick warmup with the mixed workload so allocations look realistic.
            try:
                run_wrk(args.port, endpoint="mixed", connections=args.connections)
            except Exception as exc:
                print(f"[heap-profile] {lang}: warmup wrk failed: {exc}", flush=True)

            # Trigger the heap dump on the server.
            url = f"http://127.0.0.1:{args.port}/debug/heap"
            try:
                with urllib.request.urlopen(url, timeout=120) as resp:
                    body = resp.read().decode("utf-8", errors="replace")
                print(f"[heap-profile] {lang}: {body}", flush=True)
            except Exception as exc:
                print(f"[heap-profile] {lang}: /debug/heap request failed: {exc}", flush=True)
        finally:
            stop_server(proc)

    print(f"\n[heap-profile] done. Artifacts in {HEAP_PROFILE_DIR}", flush=True)


def run_all(args: argparse.Namespace) -> None:
    if args.output:
        output_csv = Path(args.output)
    else:
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        output_csv = DATA_DIR / f"benchmarks_{ts}.csv"
        print(f"[info] No --output given; writing to {output_csv}", flush=True)
    languages: list[str] = [l.strip() for l in args.languages.split(",") if l.strip()]
    endpoints: list[str] = [e.strip() for e in args.endpoints.split(",") if e.strip()]

    # Concurrency sweep: --connections-sweep "30,60,120,240" overrides --connections.
    # Without sweep, a single connection level is used (default 30).
    if args.connections_sweep:
        try:
            connections_list = [int(c.strip()) for c in args.connections_sweep.split(",") if c.strip()]
        except ValueError:
            print(f"[ERROR] Invalid --connections-sweep: {args.connections_sweep!r}", file=sys.stderr)
            sys.exit(1)
        if not connections_list:
            print("[ERROR] --connections-sweep parsed to empty list", file=sys.stderr)
            sys.exit(1)
    else:
        connections_list = [args.connections]

    configs = _server_configs(args.port)

    # Validate requested languages exist in config
    for lang in languages:
        if lang not in configs:
            print(f"[ERROR] Unknown language '{lang}'. "
                  f"Available: {', '.join(configs.keys())}", file=sys.stderr)
            sys.exit(1)

    # Validate all binaries exist before starting (AC5)
    for lang in languages:
        _check_binary(configs[lang], lang)

    ensure_csv(output_csv)

    # Collect static system info once
    system_info = {
        "cpu_governor": get_cpu_governor(),
        "swap_mb": get_swap_mb(),
        "pi_model": get_pi_model(),
        "kernel_version": get_kernel_version(),
    }
    wrk_mode = _REMOTE_WRK_MODE or "local"
    print(f"[info] System: governor={system_info['cpu_governor']} "
          f"swap={system_info['swap_mb']}MB "
          f"model={system_info['pi_model']!r} "
          f"kernel={system_info['kernel_version']}", flush=True)
    print(f"[info] wrk: mode={wrk_mode} threads={_WRK_THREADS} "
          f"connections={','.join(str(c) for c in connections_list)} duration={_WRK_DURATION}", flush=True)
    print(f"[info] Endpoints: {', '.join(endpoints)}", flush=True)
    if args.drop_caches:
        print("[info] Page cache drop ENABLED before each measured run (requires sudo NOPASSWD on tee)", flush=True)
    if args.heap_snapshot:
        print(f"[info] Per-run memory snapshots ENABLED -> {HEAP_SNAPSHOT_DIR}", flush=True)

    baseline_temp = get_temperature_c()
    print(f"[info] Baseline temperature: {baseline_temp:.1f}°C", flush=True)
    print(f"[info] Shuffle seed: {args.seed}", flush=True)

    plan = build_run_plan(languages, endpoints, connections_list, args.runs, args.warmup, args.seed)
    total = len(plan)
    print(f"[info] Planned {total} runs ({args.warmup} warmup + {args.runs} measured "
          f"per language × {len(endpoints)} endpoints × {len(languages)} languages "
          f"× {len(connections_list)} connection level(s))", flush=True)

    # Instantiate PMIC power reader (enabled unless --no-power)
    power_reader: PmicPowerReader | None = None
    if not args.no_power:
        power_reader = PmicPowerReader(enabled=True)
        if not power_reader.enabled:
            power_reader = None

    try:
        for i, (lang, endpoint, connections, run_number, is_warmup) in enumerate(plan, 1):
            print(f"\n[{i}/{total}] {lang}/{endpoint} c={connections} "
                  f"run_number={run_number} warmup={is_warmup}", flush=True)
            execute_run(
                language=lang,
                config=configs[lang],
                run_number=run_number,
                is_warmup=is_warmup,
                port=args.port,
                output_csv=output_csv,
                system_info=system_info,
                endpoint=endpoint,
                power_reader=power_reader,
                connections=connections,
                cold_cache=args.drop_caches,
                heap_snapshot=args.heap_snapshot,
            )
            # Thermal cooldown between runs (RF4)
            thermal_cooldown(baseline_temp)
    finally:
        if power_reader is not None:
            power_reader.close()

    # Signal wrk_runner that all runs are done (sentinel quit command).
    if _REMOTE_WRK_MODE == "wait":
        import json as _json
        _WRK_RESULT_FILE.unlink(missing_ok=True)
        tmp = _WRK_REQUEST_FILE.with_suffix(".tmp")
        tmp.write_text(_json.dumps({"command": "quit"}))
        os.rename(tmp, _WRK_REQUEST_FILE)

    print(f"\n[done] Results written to {output_csv}", flush=True)

# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Benchmark harness for 2026-lang-self-hosted-pi",
    )
    parser.add_argument("--runs", type=int, default=50,
                        help="Number of measured runs per (language, endpoint, connections) cell (default: 50)")
    parser.add_argument("--warmup", type=int, default=3,
                        help="Number of warmup runs to discard (default: 3)")
    parser.add_argument("--port", type=int, default=8080,
                        help="Port servers listen on (default: 8080)")
    parser.add_argument("--output", default=None,
                        help="Output CSV path. Default: data/benchmarks_<UTC-timestamp>.csv "
                             "(timestamped to avoid overwriting prior runs).")
    parser.add_argument("--languages",
                        default=",".join(ALL_LANGUAGES),
                        help=f"Comma-separated languages to run (default: {','.join(ALL_LANGUAGES)}). "
                             f"Use 'python-1w' for single-worker Python (appendix reference).")
    parser.add_argument("--endpoints",
                        default=",".join(ALL_ENDPOINTS),
                        help=f"Comma-separated endpoints to benchmark (default: {','.join(ALL_ENDPOINTS)}). "
                             f"Options: {', '.join(ALL_ENDPOINTS)}")
    parser.add_argument("--no-power", action="store_true",
                        help="Disable PMIC power sampling. "
                             "By default, power is sampled via `vcgencmd pmic_read_adc` "
                             "on the Pi 5 (auto-disabled if vcgencmd is unavailable).")
    parser.add_argument("--seed", type=int, default=42,
                        help="RNG seed for the measured-run shuffle (default: 42). "
                             "Fixed for reproducibility of the replication package.")
    parser.add_argument("--connections", type=int, default=30,
                        help="Number of concurrent wrk connections (default: 30). "
                             "Ignored when --connections-sweep is given.")
    parser.add_argument("--connections-sweep", default=None,
                        help="Comma-separated list of concurrency levels to sweep, "
                             "e.g. '30,60,120,240'. When set, the harness runs each level "
                             "as an independent treatment (rows tagged in the `connections` CSV column). "
                             "Overrides --connections.")
    parser.add_argument("--drop-caches", action="store_true",
                        help="Run `sync && echo 3 > /proc/sys/vm/drop_caches` before each measured run. "
                             "Forces cold-cache disk reads so startup_s reflects worst case. "
                             "Requires `sudo -n tee` to succeed (configure NOPASSWD for the user, "
                             "or run the harness under sudo). Rows are tagged in the `cold_cache` CSV column.")
    parser.add_argument("--heap-snapshot", action="store_true",
                        help="For each measured run, write a per-sample memory time series "
                             "(RSS, Pss, VmData, CPU) to data/heap-snapshots/<run-id>.json. "
                             "Per-run path stored in `heap_snapshot_path` CSV column.")
    parser.add_argument("--heap-profile", action="store_true",
                        help="Run a dedicated heap-profile phase using each server's official "
                             "profiler (go pprof, tracemalloc, v8 heapsnapshot, GC.GetGCMemoryInfo, "
                             "and /proc/self/status for Rust). Artifacts are written to "
                             "data/heap-profiles/. Not appended to the CSV. When combined with the "
                             "measured run, this phase runs after all measurements.")
    parser.add_argument("--heap-profile-only", action="store_true",
                        help="Run only the heap-profile phase; skip the measured RPS/RAM runs. "
                             "Implies --heap-profile.")
    parser.add_argument("--remote-wrk", choices=["wait"],
                        help="Offload wrk to a remote machine. "
                             "'wait': Pi writes /tmp/bench_wrk_request.json and waits "
                             "for wrk_runner.py (on the Mac) to deliver results via SSH. "
                             "Requires wrk_runner.py running on the Mac.")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()

    # Configure remote wrk if requested
    if args.remote_wrk:
        _REMOTE_WRK_MODE = args.remote_wrk
        print(f"[info] Remote wrk mode: {_REMOTE_WRK_MODE} "
              f"(request={_WRK_REQUEST_FILE}, result={_WRK_RESULT_FILE})", flush=True)

    if not args.heap_profile_only:
        run_all(args)

    if args.heap_profile or args.heap_profile_only:
        run_heap_profile_phase(args)
