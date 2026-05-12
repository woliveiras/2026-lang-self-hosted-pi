#!/usr/bin/env python3
"""Compute 95% CI for key metrics."""
import pandas as pd
import numpy as np
from scipy import stats
from pathlib import Path

csv_path = Path(__file__).parent.parent / "data" / "benchmarks.csv"
df = pd.read_csv(csv_path)
df["is_warmup"] = df["is_warmup"].astype(str).str.lower()
df = df[df["is_warmup"] == "false"].copy()

metrics = {
    "ram_peak_mb": "Peak RAM (MB)",
    "ram_idle_mb": "Idle RAM (MB)",
    "rps": "RPS",
    "rps_per_mb": "RPS/MB",
    "startup_s": "Startup (s)",
    "energy_per_req_mj": "Energy/req (mJ)",
    "avg_power_w": "Avg power (W)",
    "p99_ms": "p99 (ms)",
}

languages = ["go", "rust", "python", "nodejs", "dotnet"]

for metric in metrics:
    print(f"\n=== {metrics[metric]} ({metric}) ===")
    for lang in languages:
        s = df[df["language"] == lang][metric].dropna()
        if len(s) == 0:
            print(f"  {lang}: no data")
            continue
        n = len(s)
        mean = s.mean()
        sem = stats.sem(s)
        ci = stats.t.interval(0.95, df=n-1, loc=mean, scale=sem)
        print(f"  {lang}: n={n}, mean={mean:.4f}, 95% CI=[{ci[0]:.4f}, {ci[1]:.4f}]")
