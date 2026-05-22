#!/usr/bin/env python3
"""
analyze_heap.py — Memory time-series analysis from /proc heap snapshots.

Reads JSON files from data/heap-snapshots/ and produces:
  - Per-language memory growth curves (RSS, PSS) averaged across runs
  - Peak/steady-state memory comparison bar charts
  - Memory volatility (std of RSS over time) per language
  - GC-visible sawtooth detection (RSS drop count per run)

Usage:
    python3 analysis/analyze_heap.py
    python3 analysis/analyze_heap.py --snapshots-dir data/heap-snapshots --output-dir analysis/plots/heap-snapshots

File naming convention:
    {language}_{endpoint}_c{connections}_{run_uuid}.json

Each JSON file is an array of records:
    [{"t": 0.03, "rss_kb": 9856, "pss_kb": 9840, "vm_data_kb": 84464, "cpu_pct": 0.0}, ...]
"""

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

LANGUAGES = ["go", "rust", "python", "nodejs", "dotnet"]
LANGUAGE_COLORS = {
    "go":        "#56B4E9",
    "rust":      "#E69F00",
    "python":    "#0072B2",
    "nodejs":    "#009E73",
    "dotnet":    "#CC79A7",
}

# Regex to parse filename: {lang}_{endpoint}_c{conn}_{uuid}.json
FILENAME_RE = re.compile(
    r"^(?P<lang>[a-z0-9\-]+)_(?P<endpoint>[a-z_]+)_c(?P<conn>\d+)_(?P<uuid>[0-9a-f\-]+)\.json$"
)

# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def parse_filename(name: str) -> dict | None:
    m = FILENAME_RE.match(name)
    if not m:
        return None
    return {
        "language": m.group("lang"),
        "endpoint": m.group("endpoint"),
        "connections": int(m.group("conn")),
        "uuid": m.group("uuid"),
    }


def load_snapshot(path: Path) -> list[dict]:
    with open(path) as f:
        return json.load(f)


def load_all_snapshots(snapshots_dir: Path) -> pd.DataFrame:
    """Load all snapshot files into a single DataFrame with metadata columns."""
    records = []
    files = sorted(snapshots_dir.glob("*.json"))
    for fp in files:
        meta = parse_filename(fp.name)
        if meta is None:
            continue
        try:
            data = load_snapshot(fp)
        except (json.JSONDecodeError, OSError):
            continue
        for sample in data:
            records.append({
                "language": meta["language"],
                "endpoint": meta["endpoint"],
                "connections": meta["connections"],
                "uuid": meta["uuid"],
                "t": sample["t"],
                "rss_kb": sample["rss_kb"],
                "pss_kb": sample["pss_kb"],
                "vm_data_kb": sample["vm_data_kb"],
                "cpu_pct": sample["cpu_pct"],
            })
    return pd.DataFrame(records)


# ---------------------------------------------------------------------------
# Analysis functions
# ---------------------------------------------------------------------------

def compute_per_run_stats(df: pd.DataFrame) -> pd.DataFrame:
    """Compute per-run summary: peak RSS, steady-state RSS, GC drops, etc."""
    results = []
    for (lang, endpoint, conn, uuid), grp in df.groupby(
        ["language", "endpoint", "connections", "uuid"]
    ):
        rss = grp["rss_kb"].values
        pss = grp["pss_kb"].values
        t = grp["t"].values

        # Peak and final (last 20% average as steady-state proxy)
        n = len(rss)
        tail_start = max(1, int(n * 0.8))
        steady_rss = rss[tail_start:].mean()
        steady_pss = pss[tail_start:].mean()

        # GC drop detection: count drops > 2% of current value
        drops = 0
        for i in range(1, n):
            if rss[i] < rss[i - 1] * 0.98:
                drops += 1

        # Memory growth: last 20% mean - first 20% mean
        head_end = max(1, int(n * 0.2))
        growth_kb = float(rss[tail_start:].mean() - rss[:head_end].mean())

        results.append({
            "language": lang,
            "endpoint": endpoint,
            "connections": conn,
            "uuid": uuid,
            "duration_s": float(t[-1] - t[0]) if n > 1 else 0,
            "samples": n,
            "rss_peak_kb": int(rss.max()),
            "rss_steady_kb": round(steady_rss, 1),
            "pss_peak_kb": int(pss.max()),
            "pss_steady_kb": round(steady_pss, 1),
            "rss_std_kb": round(rss.std(), 1),
            "gc_drops": drops,
            "growth_kb": round(growth_kb, 1),
            "cpu_avg_pct": round(grp["cpu_pct"].mean(), 2),
        })
    return pd.DataFrame(results)


def interpolate_timeseries(df: pd.DataFrame, lang: str, endpoint: str,
                           conn: int, n_points: int = 100) -> np.ndarray:
    """Interpolate RSS curves to uniform time grid, return (n_runs, n_points) array."""
    subset = df[
        (df["language"] == lang) &
        (df["endpoint"] == endpoint) &
        (df["connections"] == conn)
    ]
    uuids = subset["uuid"].unique()
    curves = []
    for uid in uuids:
        run = subset[subset["uuid"] == uid].sort_values("t")
        t = run["t"].values
        rss = run["rss_kb"].values
        if len(t) < 5:
            continue
        # Normalize time to [0, 1]
        t_norm = (t - t[0]) / (t[-1] - t[0]) if t[-1] > t[0] else np.zeros_like(t)
        t_grid = np.linspace(0, 1, n_points)
        rss_interp = np.interp(t_grid, t_norm, rss)
        curves.append(rss_interp)
    return np.array(curves) if curves else np.empty((0, n_points))


# ---------------------------------------------------------------------------
# Plotting
# ---------------------------------------------------------------------------

def plot_memory_curves(df: pd.DataFrame, endpoint: str, conn: int,
                       output_dir: Path, metric: str = "rss_kb"):
    """Plot averaged memory curves for all languages on a single chart."""
    fig, ax = plt.subplots(figsize=(10, 5))
    n_points = 100

    for lang in LANGUAGES:
        subset = df[
            (df["language"] == lang) &
            (df["endpoint"] == endpoint) &
            (df["connections"] == conn)
        ]
        if subset.empty:
            continue

        curves = interpolate_timeseries(df, lang, endpoint, conn, n_points)
        if curves.shape[0] == 0:
            continue

        # Convert to MB
        curves_mb = curves / 1024.0
        mean_curve = curves_mb.mean(axis=0)
        std_curve = curves_mb.std(axis=0)
        x = np.linspace(0, 100, n_points)  # % of run duration

        color = LANGUAGE_COLORS.get(lang, "#999999")
        ax.plot(x, mean_curve, color=color, label=f"{lang} (n={curves.shape[0]})", linewidth=1.5)
        ax.fill_between(x, mean_curve - std_curve, mean_curve + std_curve,
                        color=color, alpha=0.15)

    ax.set_xlabel("Run progress (%)")
    ax.set_ylabel("RSS (MB)")
    ax.set_title(f"Memory (RSS) over time — {endpoint}, c={conn}")
    ax.legend(loc="upper left")
    ax.grid(True, alpha=0.3)
    plt.tight_layout()

    fname = f"memory_curve_{endpoint}_c{conn}.png"
    fig.savefig(output_dir / fname, dpi=150)
    plt.close(fig)
    print(f"  saved {fname}")


def plot_peak_memory_bar(stats_df: pd.DataFrame, endpoint: str, conn: int,
                         output_dir: Path):
    """Bar chart of median peak RSS per language."""
    subset = stats_df[
        (stats_df["endpoint"] == endpoint) &
        (stats_df["connections"] == conn) &
        (stats_df["language"].isin(LANGUAGES))
    ]
    if subset.empty:
        return

    medians = subset.groupby("language")["rss_peak_kb"].median().reindex(LANGUAGES).dropna()
    if medians.empty:
        return

    fig, ax = plt.subplots(figsize=(8, 4))
    colors = [LANGUAGE_COLORS.get(l, "#999999") for l in medians.index]
    bars = ax.bar(medians.index, medians.values / 1024, color=colors, edgecolor="black", linewidth=0.5)

    ax.set_ylabel("Peak RSS (MB)")
    ax.set_title(f"Peak RSS — {endpoint}, c={conn}")
    ax.grid(True, alpha=0.3, axis="y")

    for bar, val in zip(bars, medians.values):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.5,
                f"{val/1024:.1f}", ha="center", va="bottom", fontsize=9)

    plt.tight_layout()
    fname = f"peak_rss_{endpoint}_c{conn}.png"
    fig.savefig(output_dir / fname, dpi=150)
    plt.close(fig)
    print(f"  saved {fname}")


def plot_gc_drops_bar(stats_df: pd.DataFrame, endpoint: str, conn: int,
                      output_dir: Path):
    """Bar chart of median GC-induced memory drops per language."""
    subset = stats_df[
        (stats_df["endpoint"] == endpoint) &
        (stats_df["connections"] == conn) &
        (stats_df["language"].isin(LANGUAGES))
    ]
    if subset.empty:
        return

    medians = subset.groupby("language")["gc_drops"].median().reindex(LANGUAGES).dropna()
    if medians.empty:
        return

    fig, ax = plt.subplots(figsize=(8, 4))
    colors = [LANGUAGE_COLORS.get(l, "#999999") for l in medians.index]
    ax.bar(medians.index, medians.values, color=colors, edgecolor="black", linewidth=0.5)

    ax.set_ylabel("GC drops per run (median)")
    ax.set_title(f"GC-induced RSS drops — {endpoint}, c={conn}")
    ax.grid(True, alpha=0.3, axis="y")
    plt.tight_layout()

    fname = f"gc_drops_{endpoint}_c{conn}.png"
    fig.savefig(output_dir / fname, dpi=150)
    plt.close(fig)
    print(f"  saved {fname}")


def plot_memory_growth(stats_df: pd.DataFrame, endpoint: str, conn: int,
                       output_dir: Path):
    """Bar chart of memory growth (last 20% - first 20% RSS) per language."""
    subset = stats_df[
        (stats_df["endpoint"] == endpoint) &
        (stats_df["connections"] == conn) &
        (stats_df["language"].isin(LANGUAGES))
    ]
    if subset.empty:
        return

    medians = subset.groupby("language")["growth_kb"].median().reindex(LANGUAGES).dropna()
    if medians.empty:
        return

    fig, ax = plt.subplots(figsize=(8, 4))
    colors = [LANGUAGE_COLORS.get(l, "#999999") for l in medians.index]
    ax.bar(medians.index, medians.values / 1024, color=colors, edgecolor="black", linewidth=0.5)

    ax.set_ylabel("Memory growth (MB)")
    ax.set_title(f"Memory growth during run — {endpoint}, c={conn}")
    ax.axhline(y=0, color="black", linewidth=0.5)
    ax.grid(True, alpha=0.3, axis="y")
    plt.tight_layout()

    fname = f"memory_growth_{endpoint}_c{conn}.png"
    fig.savefig(output_dir / fname, dpi=150)
    plt.close(fig)
    print(f"  saved {fname}")


def plot_sweep_memory(stats_df: pd.DataFrame, output_dir: Path):
    """Line chart: peak RSS vs concurrency level for get_one endpoint."""
    subset = stats_df[
        (stats_df["endpoint"] == "get_one") &
        (stats_df["language"].isin(LANGUAGES))
    ]
    if subset.empty:
        return

    conn_levels = sorted(subset["connections"].unique())
    if len(conn_levels) < 2:
        return

    fig, ax = plt.subplots(figsize=(8, 5))
    for lang in LANGUAGES:
        lang_data = subset[subset["language"] == lang]
        if lang_data.empty:
            continue
        medians = lang_data.groupby("connections")["rss_peak_kb"].median()
        color = LANGUAGE_COLORS.get(lang, "#999999")
        ax.plot(medians.index, medians.values / 1024, marker="o",
                color=color, label=lang, linewidth=1.5)

    ax.set_xlabel("Concurrent connections")
    ax.set_ylabel("Peak RSS (MB)")
    ax.set_title("Peak RSS vs concurrency — get_one")
    ax.legend()
    ax.grid(True, alpha=0.3)
    ax.set_xticks(conn_levels)
    plt.tight_layout()

    fname = "sweep_peak_rss_vs_connections.png"
    fig.savefig(output_dir / fname, dpi=150)
    plt.close(fig)
    print(f"  saved {fname}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Heap snapshot (memory time-series) analysis",
    )
    parser.add_argument(
        "--snapshots-dir",
        default=str(Path(__file__).parent.parent / "data" / "heap-snapshots"),
        help="Path to heap-snapshots directory",
    )
    parser.add_argument(
        "--output-dir",
        default=str(Path(__file__).parent / "plots" / "heap-snapshots"),
        help="Directory for output files",
    )
    args = parser.parse_args()

    snapshots_dir = Path(args.snapshots_dir)
    output_dir = Path(args.output_dir)

    if not snapshots_dir.exists():
        print(f"[ERROR] Snapshots dir not found: {snapshots_dir}", file=sys.stderr)
        sys.exit(1)

    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading snapshots from {snapshots_dir} ...")
    df = load_all_snapshots(snapshots_dir)

    if df.empty:
        print("[ERROR] No snapshot data loaded.", file=sys.stderr)
        sys.exit(1)

    n_files = df["uuid"].nunique()
    n_samples = len(df)
    print(f"  loaded {n_samples} samples from {n_files} runs")
    print(f"  languages: {sorted(df['language'].unique())}")
    print(f"  endpoints: {sorted(df['endpoint'].unique())}")
    print(f"  connections: {sorted(df['connections'].unique())}")

    # Per-run statistics
    print("\nComputing per-run statistics ...")
    stats_df = compute_per_run_stats(df)
    stats_df.to_csv(output_dir / "heap_run_stats.csv", index=False)
    print(f"  saved heap_run_stats.csv ({len(stats_df)} runs)")

    # Summary table
    print("\n" + "=" * 70)
    print("  Heap memory summary (median per language, c=30, primary languages)")
    print("=" * 70)
    primary_stats = stats_df[
        (stats_df["language"].isin(LANGUAGES)) &
        (stats_df["connections"] == 30)
    ]
    summary = primary_stats.groupby("language").agg(
        rss_peak_mb=("rss_peak_kb", lambda x: round(x.median() / 1024, 1)),
        rss_steady_mb=("rss_steady_kb", lambda x: round(x.median() / 1024, 1)),
        growth_mb=("growth_kb", lambda x: round(x.median() / 1024, 2)),
        gc_drops=("gc_drops", "median"),
        cpu_avg=("cpu_avg_pct", lambda x: round(x.median(), 1)),
        n_runs=("uuid", "count"),
    ).reindex(LANGUAGES)
    print(summary.to_string())
    summary.to_csv(output_dir / "heap_summary.csv")
    print(f"\n  saved heap_summary.csv")

    # Plots
    print("\n" + "=" * 70)
    print("  Generating plots")
    print("=" * 70)

    # Main endpoints at c=30
    endpoints_c30 = sorted(
        primary_stats[primary_stats["connections"] == 30]["endpoint"].unique()
    )
    for ep in endpoints_c30:
        plot_memory_curves(df, ep, 30, output_dir)
        plot_peak_memory_bar(stats_df, ep, 30, output_dir)
        plot_gc_drops_bar(stats_df, ep, 30, output_dir)
        plot_memory_growth(stats_df, ep, 30, output_dir)

    # Concurrency sweep (get_one at multiple conn levels)
    plot_sweep_memory(stats_df, output_dir)

    # get_one at higher conn levels
    for conn in [60, 120, 240]:
        has_data = stats_df[
            (stats_df["endpoint"] == "get_one") &
            (stats_df["connections"] == conn)
        ]
        if not has_data.empty:
            plot_memory_curves(df, "get_one", conn, output_dir)
            plot_peak_memory_bar(stats_df, "get_one", conn, output_dir)

    print(f"\nAll outputs written to {output_dir}/")


if __name__ == "__main__":
    main()
