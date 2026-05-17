#!/usr/bin/env python3
"""
analyze.py — Statistical analysis for the 2026-lang-self-hosted-pi study.

Answers RQ1–RQ4 by running descriptive stats, normality tests,
Kruskal-Wallis + Dunn post-hoc, Cohen's d effect sizes, and
Spearman correlation on the benchmark CSV produced by benchmark.py.

Usage:
    python3 analysis/analyze.py
    python3 analysis/analyze.py --csv data/benchmarks.csv --output-dir analysis/plots

Output:
    Console: all statistical tables
    Files in --output-dir:
        descriptive_stats.csv
        normality_tests.csv
        kruskal_wallis.csv
        dunn_<metric>.csv        (one per metric, if scikit-posthocs is installed)
        cohens_d_<metric>.csv   (one per metric)
        spearman_rps_energy.csv
        scatter_rps_vs_ram.png
        bar_rps.png
        bar_ram_peak_mb.png
        bar_startup_s.png
        bar_rps_per_mb.png
        bar_p99_ms.png
        bar_energy_per_req_mj.png  (only if power data present)

Dependencies:
    pip install pandas scipy matplotlib scikit-posthocs
    scikit-posthocs is optional; Dunn post-hoc is skipped if missing.
"""

import argparse
import sys
from itertools import combinations
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # non-interactive backend — safe on Pi and headless machines
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

try:
    import scikit_posthocs as sp
    _HAS_POSTHOCS = True
except ImportError:
    _HAS_POSTHOCS = False

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

LANGUAGES = ["go", "rust", "python", "nodejs", "dotnet"]

# Appendix-only variants: kept out of the primary analysis to avoid mixing
# heterogeneous treatments (e.g. python-1w is single-worker Python and would
# inflate within-group variance if pooled with the 4-worker `python` rows).
APPENDIX_LANGUAGES = ["python-1w"]

# Okabe-Ito palette — colorblind-safe
LANGUAGE_COLORS = {
    "go":        "#56B4E9",
    "rust":      "#E69F00",
    "python":    "#0072B2",
    "python-1w": "#88BBFF",
    "nodejs":    "#009E73",
    "dotnet":    "#CC79A7",
}

# Metrics to analyse and their human-readable labels
METRICS: dict[str, str] = {
    "rps":               "Requests/sec (RPS)",
    "ram_peak_mb":       "Peak RAM (MB)",
    "ram_idle_mb":       "Idle RAM (MB)",
    "startup_s":         "Startup time (s)",
    "rps_per_mb":        "RPS per MB RAM",
    "p50_ms":            "Latency p50 (ms)",
    "p99_ms":            "Latency p99 (ms)",
    "avg_power_w":       "Average power (W)",
    "energy_per_req_mj": "Energy per request (mJ)",
    # Memory shape metrics (May 2026 re-collection)
    "pss_peak_kb":       "Peak Pss (kB)",
    "vm_data_peak_kb":   "Peak VmData (kB)",
}

# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def load_data(csv_path: Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    # Normalise is_warmup: accept both bool and string representations
    df["is_warmup"] = df["is_warmup"].astype(str).str.lower()
    df = df[df["is_warmup"] == "false"].copy()
    # Forward-compat: ensure new columns exist with safe defaults if loading
    # a pre-May-2026 CSV (so the same script analyses old and new datasets).
    if "connections" not in df.columns:
        df["connections"] = 30
    if "cold_cache" not in df.columns:
        df["cold_cache"] = "false"
    for col in ("pss_peak_kb", "vm_data_peak_kb"):
        if col not in df.columns:
            df[col] = pd.NA
    df["connections"] = pd.to_numeric(df["connections"], errors="coerce").fillna(30).astype(int)
    df["cold_cache"] = df["cold_cache"].astype(str).str.lower()
    return df


def filter_primary(df: pd.DataFrame, connections: int = 30, cold_cache: bool = False) -> pd.DataFrame:
    """Return the canonical slice used for RQ1–RQ4 main tables.

    By default this is c=30 + warm cache + only the 5 primary languages.
    Pass ``connections=None`` or ``cold_cache=None`` to keep all values.
    """
    out = df[df["language"].isin(LANGUAGES)].copy()
    if connections is not None:
        out = out[out["connections"] == connections]
    if cold_cache is not None:
        flag = "true" if cold_cache else "false"
        out = out[out["cold_cache"] == flag]
    return out


# ---------------------------------------------------------------------------
# Descriptive statistics
# ---------------------------------------------------------------------------

def descriptive_stats(df: pd.DataFrame) -> pd.DataFrame:
    records = []
    for lang in LANGUAGES:
        sub = df[df["language"] == lang]
        if sub.empty:
            continue
        for col, label in METRICS.items():
            if col not in sub.columns:
                continue
            series = sub[col].dropna()
            if series.empty:
                continue
            records.append({
                "language": lang,
                "metric":   col,
                "n":        len(series),
                "mean":     round(series.mean(), 4),
                "sd":       round(series.std(ddof=1), 4),
                "median":   round(series.median(), 4),
                "iqr":      round(series.quantile(0.75) - series.quantile(0.25), 4),
                "min":      round(series.min(), 4),
                "max":      round(series.max(), 4),
            })
    return pd.DataFrame(records)


# ---------------------------------------------------------------------------
# Normality — Shapiro-Wilk
# ---------------------------------------------------------------------------

def normality_tests(df: pd.DataFrame) -> pd.DataFrame:
    """Shapiro-Wilk per metric per language. N=30 is sufficient for this test."""
    records = []
    for lang in LANGUAGES:
        sub = df[df["language"] == lang]
        if sub.empty:
            continue
        for col in METRICS:
            if col not in sub.columns:
                continue
            series = sub[col].dropna()
            if len(series) < 3:
                continue
            stat, p = stats.shapiro(series)
            records.append({
                "language":  lang,
                "metric":    col,
                "shapiro_w": round(float(stat), 4),
                "p_value":   round(float(p), 4),
                "normal":    p > 0.05,
            })
    return pd.DataFrame(records)


# ---------------------------------------------------------------------------
# Kruskal-Wallis (non-parametric omnibus test)
# ---------------------------------------------------------------------------

def kruskal_wallis_tests(df: pd.DataFrame) -> pd.DataFrame:
    records = []
    for col in METRICS:
        if col not in df.columns:
            continue
        groups = [
            df[df["language"] == lang][col].dropna().values
            for lang in LANGUAGES
        ]
        groups = [g for g in groups if len(g) > 0]
        if len(groups) < 2:
            continue
        h, p = stats.kruskal(*groups)
        k = len(groups)
        N = sum(len(g) for g in groups)
        epsilon_sq = (float(h) - k + 1) / (N - k) if N > k else float("nan")
        records.append({
            "metric":      col,
            "H":           round(float(h), 4),
            "p_value":     round(float(p), 6),
            "significant": p < 0.05,
            "epsilon_sq":  round(epsilon_sq, 4),
        })
    return pd.DataFrame(records)


# ---------------------------------------------------------------------------
# Dunn post-hoc (Bonferroni corrected) — requires scikit-posthocs
# ---------------------------------------------------------------------------

def dunn_tests(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    if not _HAS_POSTHOCS:
        return {}
    results: dict[str, pd.DataFrame] = {}
    for col in METRICS:
        if col not in df.columns:
            continue
        sub = df[["language", col]].dropna()
        if sub["language"].nunique() < 2:
            continue
        try:
            result = sp.posthoc_dunn(
                sub, val_col=col, group_col="language", p_adjust="bonferroni"
            )
            results[col] = result
        except Exception:
            pass
    return results


# ---------------------------------------------------------------------------
# Cohen's d (pairwise effect size)
# ---------------------------------------------------------------------------

def _cohens_d(a: np.ndarray, b: np.ndarray) -> float:
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return float("nan")
    s_pooled = np.sqrt(
        ((n1 - 1) * float(np.std(a, ddof=1)) ** 2 + (n2 - 1) * float(np.std(b, ddof=1)) ** 2)
        / (n1 + n2 - 2)
    )
    if s_pooled == 0:
        return 0.0
    return abs(float(np.mean(a)) - float(np.mean(b))) / s_pooled


def pairwise_cohens_d(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    results: dict[str, pd.DataFrame] = {}
    for col in METRICS:
        if col not in df.columns:
            continue
        records = []
        for lang_a, lang_b in combinations(LANGUAGES, 2):
            a = df[df["language"] == lang_a][col].dropna().values
            b = df[df["language"] == lang_b][col].dropna().values
            if len(a) == 0 or len(b) == 0:
                continue
            d = _cohens_d(a, b)
            records.append({
                "lang_a":    lang_a,
                "lang_b":    lang_b,
                "cohens_d":  round(d, 4),
                "magnitude": _effect_magnitude(d),
            })
        if records:
            results[col] = pd.DataFrame(records)
    return results


def _effect_magnitude(d: float) -> str:
    if np.isnan(d):
        return "n/a"
    d = abs(d)
    if d < 0.2:
        return "negligible"
    if d < 0.5:
        return "small"
    if d < 0.8:
        return "medium"
    return "large"


# ---------------------------------------------------------------------------
# Spearman correlation: RPS vs energy per request (RQ4)
# ---------------------------------------------------------------------------

def spearman_correlation(df: pd.DataFrame) -> pd.DataFrame:
    if "energy_per_req_mj" not in df.columns:
        return pd.DataFrame()
    # Only include rows where energy was actually measured
    sub = df[df["energy_per_req_mj"] > 0]
    if sub.empty:
        return pd.DataFrame()
    records = []
    for lang in LANGUAGES:
        lang_sub = sub[sub["language"] == lang][["rps", "energy_per_req_mj"]].dropna()
        if len(lang_sub) < 3:
            continue
        r, p = stats.spearmanr(lang_sub["rps"], lang_sub["energy_per_req_mj"])
        records.append({
            "language":   lang,
            "spearman_r": round(float(r), 4),
            "p_value":    round(float(p), 4),
            "significant": p < 0.05,
        })
    return pd.DataFrame(records)


# ---------------------------------------------------------------------------
# Per-endpoint analysis (endpoint-first refactor)
# ---------------------------------------------------------------------------

ENDPOINTS = ["get_list", "get_one", "post", "put", "delete"]

# `mixed` is a single-window realistic workload mix (30/35/15/10/10).
# It is analysed separately from the per-endpoint tables because the
# weighted aggregate is computed analytically over ENDPOINTS, while
# `mixed` is the empirical counterpart.
MIXED_ENDPOINT = "mixed"

# Endpoints used for weighted aggregation.
AGGREGATE_ENDPOINTS = ["get_list", "get_one", "post", "put", "delete"]

# Workload mix weights — declared assumption for weighted aggregation.
# Weights are defined over all 5 endpoints.
WORKLOAD_MIXES: dict[str, dict[str, float]] = {
    "read-heavy": {
        "get_list": 0.30,
        "get_one":  0.35,
        "post":     0.15,
        "put":      0.10,
        "delete":   0.10,
    },
    "uniform": {
        "get_list": 0.20,
        "get_one":  0.20,
        "post":     0.20,
        "put":      0.20,
        "delete":   0.20,
    },
    "write-heavy": {
        "get_list": 0.10,
        "get_one":  0.20,
        "post":     0.30,
        "put":      0.25,
        "delete":   0.15,
    },
}

# Endpoint-variant metrics (depend on which endpoint was tested)
ENDPOINT_VARIANT_METRICS = [
    "rps", "rps_per_mb", "p99_ms", "ram_peak_mb",
    "energy_per_req_mj", "avg_power_w",
    "pss_peak_kb", "vm_data_peak_kb",
]

# Metrics where median is used as the central tendency estimator
# instead of mean, due to heavy right-skewness (energy_per_req_mj
# is derived as P×t/N; low-RPS outlier runs amplify energy by 1/RPS,
# producing extreme right tails that make mean+parametric CI unreliable).
MEDIAN_AGGREGATE_METRICS = {"energy_per_req_mj"}


def per_endpoint_descriptive_stats(df: pd.DataFrame) -> pd.DataFrame:
    """Descriptive statistics grouped by (language, endpoint)."""
    records = []
    for lang in LANGUAGES:
        for ep in ENDPOINTS:
            sub = df[(df["language"] == lang) & (df["endpoint"] == ep)]
            if sub.empty:
                continue
            for col in ENDPOINT_VARIANT_METRICS:
                if col not in sub.columns:
                    continue
                series = sub[col].dropna()
                if series.empty:
                    continue
                n = len(series)
                mean = series.mean()
                sd = series.std(ddof=1) if n > 1 else 0.0
                ci_half = stats.t.ppf(0.975, n - 1) * sd / np.sqrt(n) if n > 1 else 0.0
                records.append({
                    "language": lang,
                    "endpoint": ep,
                    "metric":   col,
                    "n":        n,
                    "mean":     round(mean, 4),
                    "sd":       round(sd, 4),
                    "ci_lo":    round(mean - ci_half, 4),
                    "ci_hi":    round(mean + ci_half, 4),
                    "median":   round(float(series.median()), 4),
                    "iqr":      round(float(series.quantile(0.75) - series.quantile(0.25)), 4),
                })
    return pd.DataFrame(records)


def per_endpoint_kruskal_wallis(df: pd.DataFrame) -> pd.DataFrame:
    """Kruskal-Wallis test per endpoint per metric (N=30 per group, k=5)."""
    records = []
    for ep in ENDPOINTS:
        ep_df = df[df["endpoint"] == ep]
        for col in ENDPOINT_VARIANT_METRICS:
            if col not in ep_df.columns:
                continue
            groups = [
                ep_df[ep_df["language"] == lang][col].dropna().values
                for lang in LANGUAGES
            ]
            groups = [g for g in groups if len(g) > 0]
            if len(groups) < 2:
                continue
            h, p = stats.kruskal(*groups)
            k = len(groups)
            N = sum(len(g) for g in groups)
            eta_sq = (float(h) - k + 1) / (N - k) if N > k else float("nan")
            records.append({
                "endpoint":    ep,
                "metric":      col,
                "H":           round(float(h), 4),
                "p_value":     round(float(p), 6),
                "significant": p < 0.05,
                "eta_sq":      round(eta_sq, 4),
            })
    return pd.DataFrame(records)


def per_endpoint_dunn(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Dunn post-hoc per endpoint per metric. Returns dict keyed by 'endpoint_metric'."""
    if not _HAS_POSTHOCS:
        return {}
    results: dict[str, pd.DataFrame] = {}
    for ep in ENDPOINTS:
        ep_df = df[df["endpoint"] == ep]
        for col in ENDPOINT_VARIANT_METRICS:
            if col not in ep_df.columns:
                continue
            sub = ep_df[["language", col]].dropna()
            if sub["language"].nunique() < 2:
                continue
            try:
                result = sp.posthoc_dunn(
                    sub, val_col=col, group_col="language", p_adjust="bonferroni"
                )
                results[f"{ep}_{col}"] = result
            except Exception:
                pass
    return results


def _holm_bonferroni(pvals: np.ndarray) -> np.ndarray:
    """Apply Holm-Bonferroni step-down correction. Returns adjusted p-values."""
    m = len(pvals)
    if m == 0:
        return pvals
    order = np.argsort(pvals)
    sorted_p = pvals[order]
    adjusted = np.empty(m)
    cummax = 0.0
    for i in range(m):
        adj = sorted_p[i] * (m - i)
        adj = min(adj, 1.0)
        cummax = max(cummax, adj)
        adjusted[i] = cummax
    result = np.empty(m)
    result[order] = adjusted
    return result


def family_wide_holm(df: pd.DataFrame) -> pd.DataFrame:
    """Collect all per-endpoint Dunn raw p-values, apply Holm-Bonferroni across
    the full family of tests, and return a DataFrame with corrected p-values."""
    if not _HAS_POSTHOCS:
        return pd.DataFrame()
    records = []
    for ep in ENDPOINTS:
        ep_df = df[df["endpoint"] == ep]
        for col in ENDPOINT_VARIANT_METRICS:
            if col not in ep_df.columns:
                continue
            sub = ep_df[["language", col]].dropna()
            if sub["language"].nunique() < 2:
                continue
            try:
                raw = sp.posthoc_dunn(
                    sub, val_col=col, group_col="language", p_adjust=None
                )
                for lang_a, lang_b in combinations(LANGUAGES, 2):
                    if lang_a in raw.index and lang_b in raw.columns:
                        records.append({
                            "endpoint": ep,
                            "metric": col,
                            "pair": f"{lang_a} vs {lang_b}",
                            "p_raw": raw.loc[lang_a, lang_b],
                        })
            except Exception:
                pass
    if not records:
        return pd.DataFrame()
    result = pd.DataFrame(records)
    result["p_holm"] = _holm_bonferroni(result["p_raw"].values)
    result["sig_holm"] = result["p_holm"] < 0.05
    result = result.sort_values("p_raw").reset_index(drop=True)
    return result


def per_endpoint_cohens_d(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Pairwise Cohen's d per endpoint per metric. Returns dict keyed by 'endpoint_metric'."""
    results: dict[str, pd.DataFrame] = {}
    for ep in ENDPOINTS:
        ep_df = df[df["endpoint"] == ep]
        for col in ENDPOINT_VARIANT_METRICS:
            if col not in ep_df.columns:
                continue
            records = []
            for lang_a, lang_b in combinations(LANGUAGES, 2):
                a = ep_df[ep_df["language"] == lang_a][col].dropna().values
                b = ep_df[ep_df["language"] == lang_b][col].dropna().values
                if len(a) == 0 or len(b) == 0:
                    continue
                d = _cohens_d(a, b)
                records.append({
                    "lang_a":    lang_a,
                    "lang_b":    lang_b,
                    "cohens_d":  round(d, 4),
                    "magnitude": _effect_magnitude(d),
                })
            if records:
                results[f"{ep}_{col}"] = pd.DataFrame(records)
    return results


def weighted_aggregate(df: pd.DataFrame) -> pd.DataFrame:
    """Compute weighted central tendency per language using declared workload mixes.

    Uses AGGREGATE_ENDPOINTS with weights that sum to 1.0.
    For each (language, mix), the weighted value is:
        sum(weight_e * estimator(values_e) for e in AGGREGATE_ENDPOINTS)

    For most metrics the estimator is np.mean.  For metrics in
    MEDIAN_AGGREGATE_METRICS (e.g. energy_per_req_mj) the estimator is
    np.median, because those distributions are heavily right-skewed and
    mean + parametric CI would be misleading (CIs can go negative for a
    strictly-positive quantity).

    Bootstrap 95% CI: resample 30 runs per endpoint 10000 times,
    compute weighted value each time, take 2.5th and 97.5th percentiles.
    """
    rng = np.random.default_rng(42)
    n_boot = 10_000
    records = []

    for mix_name, weights in WORKLOAD_MIXES.items():
        for lang in LANGUAGES:
            for col in ENDPOINT_VARIANT_METRICS:
                if col not in df.columns:
                    continue

                use_median = col in MEDIAN_AGGREGATE_METRICS
                estimator = np.median if use_median else np.mean

                # Gather per-endpoint arrays
                ep_data: dict[str, np.ndarray] = {}
                for ep in AGGREGATE_ENDPOINTS:
                    vals = df[(df["language"] == lang) & (df["endpoint"] == ep)][col].dropna().values
                    if len(vals) == 0:
                        break
                    ep_data[ep] = vals
                if len(ep_data) != len(AGGREGATE_ENDPOINTS):
                    continue

                # Point estimate: weighted central tendency of per-endpoint values
                weighted_val = sum(
                    weights[ep] * float(estimator(ep_data[ep]))
                    for ep in AGGREGATE_ENDPOINTS
                )

                # Bootstrap CI
                boot_vals = np.empty(n_boot)
                for b in range(n_boot):
                    wv = 0.0
                    for ep in AGGREGATE_ENDPOINTS:
                        sample = rng.choice(ep_data[ep], size=len(ep_data[ep]), replace=True)
                        wv += weights[ep] * float(estimator(sample))
                    boot_vals[b] = wv
                ci_lo = float(np.percentile(boot_vals, 2.5))
                ci_hi = float(np.percentile(boot_vals, 97.5))

                records.append({
                    "mix":      mix_name,
                    "language": lang,
                    "metric":   col,
                    "weighted_mean": round(weighted_val, 4),
                    "ci_lo":    round(ci_lo, 4),
                    "ci_hi":    round(ci_hi, 4),
                    "estimator": "median" if use_median else "mean",
                })

    return pd.DataFrame(records)


# ---------------------------------------------------------------------------
# Concurrency sweep, mixed workload, python-worker appendix
# ---------------------------------------------------------------------------

def concurrency_sweep_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Summarise (language, connections) cells for the saturation analysis.

    Operates on whatever connection levels are present in the slice; if the
    dataset has only c=30 this returns the base table. Aimed at the
    `get_one` endpoint by default since that is the dominant read path used
    in the paper's saturation discussion.
    """
    records = []
    for ep in sorted(df["endpoint"].unique()):
        sub_ep = df[df["endpoint"] == ep]
        connection_levels = sorted(sub_ep["connections"].unique())
        if len(connection_levels) < 2 and connection_levels == [30]:
            # No sweep data for this endpoint
            continue
        for lang in sorted(sub_ep["language"].unique()):
            for c in connection_levels:
                sub = sub_ep[(sub_ep["language"] == lang) & (sub_ep["connections"] == c)]
                if sub.empty:
                    continue
                series_rps = sub["rps"].dropna()
                series_p99 = sub["p99_ms"].dropna()
                series_err = sub["errors"].dropna()
                records.append({
                    "endpoint":     ep,
                    "language":     lang,
                    "connections":  c,
                    "n":            len(series_rps),
                    "rps_median":   round(series_rps.median(), 2) if not series_rps.empty else float("nan"),
                    "rps_iqr":      round(series_rps.quantile(0.75) - series_rps.quantile(0.25), 2)
                                    if not series_rps.empty else float("nan"),
                    "p99_median":   round(series_p99.median(), 3) if not series_p99.empty else float("nan"),
                    "errors_total": int(series_err.sum()) if not series_err.empty else 0,
                })
    return pd.DataFrame(records)


def mixed_workload_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Descriptive stats for the empirical mixed-workload endpoint.

    Complements the analytic weighted_aggregate(): the mixed endpoint is
    a single wrk window with 30/35/15/10/10 mix of all 5 CRUD operations.
    Returns an empty DataFrame if no `mixed` rows are present.
    """
    sub_all = df[df["endpoint"] == MIXED_ENDPOINT]
    if sub_all.empty:
        return pd.DataFrame()
    records = []
    for lang in sorted(sub_all["language"].unique()):
        sub = sub_all[sub_all["language"] == lang]
        for col in ENDPOINT_VARIANT_METRICS:
            if col not in sub.columns:
                continue
            series = sub[col].dropna()
            if series.empty:
                continue
            records.append({
                "language": lang,
                "metric":   col,
                "n":        len(series),
                "median":   round(series.median(), 4),
                "iqr":      round(series.quantile(0.75) - series.quantile(0.25), 4),
                "min":      round(series.min(), 4),
                "max":      round(series.max(), 4),
            })
    return pd.DataFrame(records)


def python_workers_comparison(df: pd.DataFrame) -> pd.DataFrame:
    """Side-by-side rps / ram_peak / rps_per_mb median for python vs python-1w.

    Used as the appendix table. Returns an empty DataFrame if either
    language is missing from the dataset.
    """
    langs_present = set(df["language"].unique())
    if not {"python", "python-1w"}.issubset(langs_present):
        return pd.DataFrame()
    records = []
    for ep in sorted(df["endpoint"].unique()):
        for lang in ("python", "python-1w"):
            sub = df[(df["language"] == lang) & (df["endpoint"] == ep)]
            if sub.empty:
                continue
            records.append({
                "endpoint":         ep,
                "language":         lang,
                "n":                len(sub),
                "rps_median":       round(sub["rps"].median(), 2),
                "ram_peak_median":  round(sub["ram_peak_mb"].median(), 2),
                "ram_idle_median":  round(sub["ram_idle_mb"].median(), 2),
                "rps_per_mb_median": round(sub["rps_per_mb"].median(), 4),
                "pss_peak_kb_median": round(sub["pss_peak_kb"].median(), 1)
                                     if "pss_peak_kb" in sub.columns and sub["pss_peak_kb"].notna().any()
                                     else float("nan"),
            })
    return pd.DataFrame(records)


def cold_cache_startup_comparison(df: pd.DataFrame) -> pd.DataFrame:
    """Compare startup_s under warm vs cold page cache, when both are present.

    Returns an empty DataFrame if no cold-cache rows exist.
    """
    if df["cold_cache"].nunique() < 2:
        return pd.DataFrame()
    records = []
    for lang in sorted(df["language"].unique()):
        for flag in ("false", "true"):
            sub = df[(df["language"] == lang) & (df["cold_cache"] == flag)]
            if sub.empty:
                continue
            series = sub["startup_s"].dropna()
            if series.empty:
                continue
            records.append({
                "language":      lang,
                "cold_cache":    flag,
                "n":             len(series),
                "startup_median": round(series.median(), 4),
                "startup_p95":    round(series.quantile(0.95), 4),
                "startup_max":    round(series.max(), 4),
            })
    return pd.DataFrame(records)


# ---------------------------------------------------------------------------
# Plots
# ---------------------------------------------------------------------------

def _present_languages(df: pd.DataFrame) -> list[str]:
    """Languages present in the data, preserving canonical order."""
    present = set(df["language"].unique())
    return [lang for lang in LANGUAGES if lang in present]


def plot_scatter_rps_vs_ram(df: pd.DataFrame, output_dir: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 6))
    langs = _present_languages(df)
    for lang in langs:
        sub = df[df["language"] == lang]
        ax.scatter(
            sub["ram_peak_mb"], sub["rps"],
            label=lang,
            color=LANGUAGE_COLORS.get(lang, "#888"),
            alpha=0.7,
            s=40,
        )
    ax.set_xlabel("Peak RAM (MB)")
    ax.set_ylabel("Requests/sec (RPS)")
    ax.set_title("Throughput vs Peak RAM — efficiency frontier (RQ1 + RQ2)")
    ax.legend()
    fig.tight_layout()
    path = output_dir / "scatter_rps_vs_ram.png"
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"  saved {path.name}")


def plot_box(df: pd.DataFrame, metric: str, output_dir: Path,
             dunn_df: pd.DataFrame | None = None) -> None:
    """Box plot with jittered strip overlay. Replaces bar charts."""
    langs = _present_languages(df)
    data = [df[df["language"] == lang][metric].dropna().values for lang in langs]
    colors = [LANGUAGE_COLORS.get(lang, "#888") for lang in langs]

    fig, ax = plt.subplots(figsize=(7, 5))

    bp = ax.boxplot(
        data, positions=range(len(langs)), widths=0.5, patch_artist=True,
        showfliers=False, medianprops=dict(color="black", linewidth=1.5),
    )
    for patch, color in zip(bp["boxes"], colors):
        patch.set_facecolor(color)
        patch.set_alpha(0.6)

    # Jittered strip overlay
    rng = np.random.default_rng(42)
    for i, (vals, color) in enumerate(zip(data, colors)):
        jitter = rng.uniform(-0.15, 0.15, size=len(vals))
        ax.scatter(
            np.full_like(vals, i, dtype=float) + jitter, vals,
            color=color, alpha=0.4, s=12, edgecolors="none",
        )

    # Significance markers — mark Python as outlier vs all others
    if dunn_df is not None:
        _add_significance_brackets(ax, langs, data, dunn_df)

    ax.set_xticks(range(len(langs)))
    ax.set_xticklabels(langs)
    ax.set_ylabel(METRICS.get(metric, metric))
    ax.set_title(f"{METRICS.get(metric, metric)} by language")
    fig.tight_layout()
    path = output_dir / f"box_{metric}.png"
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"  saved {path.name}")


def _add_significance_brackets(
    ax: plt.Axes,
    langs: list[str],
    data: list[np.ndarray],
    dunn_df: pd.DataFrame,
) -> None:
    """Add significance brackets between Python and each other language."""
    if "python" not in langs:
        return
    py_idx = langs.index("python")
    y_max = max(np.max(d) for d in data if len(d) > 0)
    y_step = y_max * 0.06
    offset = 0
    for i, lang in enumerate(langs):
        if lang == "python":
            continue
        try:
            p = dunn_df.loc[lang, "python"] if lang in dunn_df.index else dunn_df.loc["python", lang]
        except KeyError:
            continue
        if p < 0.001:
            marker = "***"
        elif p < 0.01:
            marker = "**"
        elif p < 0.05:
            marker = "*"
        else:
            continue  # only mark significant pairs
        y = y_max + y_step * (1 + offset)
        ax.plot([i, i, py_idx, py_idx], [y - y_step * 0.2, y, y, y - y_step * 0.2],
                lw=0.8, color="0.3")
        ax.text((i + py_idx) / 2, y, marker, ha="center", va="bottom",
                fontsize=8, color="0.3")
        offset += 1
    ax.set_ylim(top=y_max + y_step * (offset + 2))


# ---------------------------------------------------------------------------
# Console output helpers
# ---------------------------------------------------------------------------

def _separator(title: str) -> None:
    bar = "=" * 64
    print(f"\n{bar}")
    print(f"  {title}")
    print(bar)


def _print_df(df: pd.DataFrame) -> None:
    if df.empty:
        print("  (no data)")
    else:
        print(df.to_string(index=False))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Statistical analysis for 2026-lang-self-hosted-pi",
    )
    parser.add_argument(
        "--csv",
        default=str(Path(__file__).parent.parent / "data" / "benchmarks.csv"),
        help="Path to benchmarks CSV (default: data/benchmarks.csv)",
    )
    parser.add_argument(
        "--output-dir",
        default=str(Path(__file__).parent / "plots"),
        help="Directory for output files (default: analysis/plots/)",
    )
    args = parser.parse_args()

    csv_path   = Path(args.csv)
    output_dir = Path(args.output_dir)

    if not csv_path.exists():
        print(f"[ERROR] CSV not found: {csv_path}", file=sys.stderr)
        print("        Run benchmark.py first to collect data.", file=sys.stderr)
        sys.exit(1)

    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading data from {csv_path} ...")
    df_raw = load_data(csv_path)

    if df_raw.empty:
        print("[ERROR] No measured rows found. Are all rows warmup?", file=sys.stderr)
        sys.exit(1)

    # Slice the canonical RQ1-RQ4 dataset: c=30, warm cache, primary languages only.
    # Appendix / sweep / mixed / python-1w analyses use df_raw separately below.
    df = filter_primary(df_raw, connections=30, cold_cache=False)
    if df.empty:
        print("[WARN] Primary slice (c=30, warm cache, 5 main languages) is empty; "
              "falling back to full dataset.", file=sys.stderr)
        df = df_raw[df_raw["language"].isin(LANGUAGES)].copy()

    n_langs = df["language"].nunique()
    langs_found = sorted(df["language"].unique())
    print(f"  primary slice: {len(df)} measured rows | {n_langs} languages: {langs_found}")
    print(f"  full dataset:  {len(df_raw)} measured rows "
          f"(connection levels: {sorted(df_raw['connections'].unique())}, "
          f"cold_cache: {sorted(df_raw['cold_cache'].unique())})")

    # ------------------------------------------------------------------
    # Descriptive statistics
    # ------------------------------------------------------------------
    _separator("Descriptive Statistics (mean, SD, median, IQR)")
    desc = descriptive_stats(df)
    _print_df(desc)
    desc.to_csv(output_dir / "descriptive_stats.csv", index=False)

    # RPS/MB summary table (RQ2)
    _separator("RPS per MB RAM — throughput/RAM ratio (RQ2)")
    rps_per_mb = (
        df.groupby("language")["rps_per_mb"]
        .agg(n="count", mean="mean", sd="std", median="median")
        .round(4)
        .reindex([l for l in LANGUAGES if l in df["language"].unique()])
    )
    _print_df(rps_per_mb.reset_index())

    # ------------------------------------------------------------------
    # Normality
    # ------------------------------------------------------------------
    _separator("Shapiro-Wilk Normality Tests (p > 0.05 → normal)")
    norm = normality_tests(df)
    _print_df(norm)
    norm.to_csv(output_dir / "normality_tests.csv", index=False)

    # ------------------------------------------------------------------
    # Kruskal-Wallis
    # ------------------------------------------------------------------
    _separator("Kruskal-Wallis H Test (omnibus, across all languages)")
    kw = kruskal_wallis_tests(df)
    _print_df(kw)
    kw.to_csv(output_dir / "kruskal_wallis.csv", index=False)

    # ------------------------------------------------------------------
    # Dunn post-hoc
    # ------------------------------------------------------------------
    dunn: dict[str, pd.DataFrame] = {}
    if _HAS_POSTHOCS:
        dunn = dunn_tests(df)
        if dunn:
            _separator("Dunn Post-hoc Tests (Bonferroni corrected p-values)")
            for metric, result_df in dunn.items():
                print(f"\n  Metric: {metric}")
                print(result_df.to_string())
                result_df.to_csv(output_dir / f"dunn_{metric}.csv")
    else:
        print(
            "\n[NOTE] Dunn post-hoc skipped — scikit-posthocs not installed.\n"
            "       Install with: pip install scikit-posthocs"
        )

    # ------------------------------------------------------------------
    # Cohen's d
    # ------------------------------------------------------------------
    _separator("Cohen's d — Pairwise Effect Sizes")
    cd = pairwise_cohens_d(df)
    for metric, result_df in cd.items():
        print(f"\n  Metric: {metric}")
        _print_df(result_df)
        result_df.to_csv(output_dir / f"cohens_d_{metric}.csv", index=False)

    # ------------------------------------------------------------------
    # Spearman correlation RPS vs energy (RQ4)
    # ------------------------------------------------------------------
    spearman = spearman_correlation(df)
    if not spearman.empty:
        _separator("Spearman Correlation: RPS vs Energy per Request (RQ4)")
        _print_df(spearman)
        spearman.to_csv(output_dir / "spearman_rps_energy.csv", index=False)
    else:
        print(
            "\n[NOTE] Spearman correlation skipped — no energy data present.\n"
            "       Run the benchmark on a Pi 5 (with vcgencmd available) to collect\n"
            "       PMIC-based RQ4 data, or remove --no-power if it was set."
        )

    # ------------------------------------------------------------------
    # Binary size summary (constant per language — no statistical tests)
    # ------------------------------------------------------------------
    if "binary_size_bytes" in df.columns:
        _separator("Binary / Deployment Size per Language (RQ3)")
        binary = (
            df.groupby("language")["binary_size_bytes"]
            .first()
            .reindex([l for l in LANGUAGES if l in df["language"].unique()])
            .reset_index()
        )
        binary["binary_size_kb"] = (binary["binary_size_bytes"] / 1024).round(1)
        binary["binary_size_mb"] = (binary["binary_size_bytes"] / (1024 * 1024)).round(2)
        _print_df(binary)
        binary.to_csv(output_dir / "binary_size_summary.csv", index=False)

    # ------------------------------------------------------------------
    # Per-endpoint analysis (endpoint-first refactor)
    # ------------------------------------------------------------------
    _separator("Per-Endpoint Descriptive Statistics")
    pe_desc = per_endpoint_descriptive_stats(df)
    _print_df(pe_desc)
    pe_desc.to_csv(output_dir / "per_endpoint_descriptive.csv", index=False)

    _separator("Per-Endpoint Kruskal-Wallis Tests")
    pe_kw = per_endpoint_kruskal_wallis(df)
    _print_df(pe_kw)
    pe_kw.to_csv(output_dir / "per_endpoint_kw.csv", index=False)

    pe_dunn: dict[str, pd.DataFrame] = {}
    if _HAS_POSTHOCS:
        pe_dunn = per_endpoint_dunn(df)
        if pe_dunn:
            _separator("Per-Endpoint Dunn Post-hoc Tests")
            for key, result_df in pe_dunn.items():
                print(f"\n  {key}")
                print(result_df.to_string())
                result_df.to_csv(output_dir / f"per_endpoint_dunn_{key}.csv")

        # Family-wide Holm-Bonferroni correction
        holm_df = family_wide_holm(df)
        if not holm_df.empty:
            _separator("Family-Wide Holm-Bonferroni Correction")
            total = len(holm_df)
            sig = holm_df["sig_holm"].sum()
            print(f"  Total pairwise tests: {total}")
            print(f"  Significant after Holm: {sig} ({100*sig/total:.1f}%)")
            print(f"  Lost vs per-metric Bonferroni: {(holm_df['p_raw'] < 0.05).sum() - sig}")
            print()
            # Show borderline cases (raw < 0.05 but Holm non-significant)
            border = holm_df[(holm_df["p_raw"] < 0.05) & (~holm_df["sig_holm"])]
            if not border.empty:
                print("  Borderline (raw p < 0.05, Holm n.s.):")
                for _, r in border.iterrows():
                    print(f"    {r['endpoint']} {r['metric']} {r['pair']}: "
                          f"p_raw={r['p_raw']:.6f}, p_holm={r['p_holm']:.4f}")
            holm_df.to_csv(output_dir / "holm_bonferroni_family.csv", index=False)

    _separator("Per-Endpoint Cohen's d")
    pe_cd = per_endpoint_cohens_d(df)
    for key, result_df in pe_cd.items():
        print(f"\n  {key}")
        _print_df(result_df)
        result_df.to_csv(output_dir / f"per_endpoint_cohens_d_{key}.csv", index=False)

    _separator("Weighted Aggregate (3 workload mixes)")
    wa = weighted_aggregate(df)
    _print_df(wa)
    wa.to_csv(output_dir / "weighted_aggregate.csv", index=False)

    # Sensitivity analysis summary: pivot read-heavy vs uniform vs write-heavy
    if not wa.empty:
        _separator("Sensitivity Analysis — Weighted RPS by Mix")
        sens = wa[wa["metric"] == "rps"].pivot_table(
            index="language", columns="mix", values="weighted_mean"
        ).reindex([l for l in LANGUAGES if l in wa["language"].unique()])
        _print_df(sens.reset_index())
        sens.reset_index().to_csv(output_dir / "sensitivity_analysis.csv", index=False)

    # ------------------------------------------------------------------
    # Plots
    # ------------------------------------------------------------------
    _separator("Generating plots")
    plot_scatter_rps_vs_ram(df, output_dir)

    for metric in ["rps", "ram_peak_mb", "ram_idle_mb", "startup_s", "rps_per_mb", "p99_ms"]:
        if metric in df.columns:
            dunn_metric = dunn.get(metric) if _HAS_POSTHOCS else None
            plot_box(df, metric, output_dir, dunn_df=dunn_metric)

    if "avg_power_w" in df.columns and (df["avg_power_w"] > 0).any():
        dunn_power = dunn.get("avg_power_w") if _HAS_POSTHOCS else None
        plot_box(df, "avg_power_w", output_dir, dunn_df=dunn_power)

    if "energy_per_req_mj" in df.columns and (df["energy_per_req_mj"] > 0).any():
        dunn_energy = dunn.get("energy_per_req_mj") if _HAS_POSTHOCS else None
        plot_box(df, "energy_per_req_mj", output_dir, dunn_df=dunn_energy)

    # ------------------------------------------------------------------
    # Concurrency sweep (Phase 2 of May 2026 re-collection)
    # ------------------------------------------------------------------
    sweep_df = concurrency_sweep_summary(df_raw[df_raw["language"].isin(LANGUAGES)])
    if not sweep_df.empty:
        _separator("Concurrency sweep summary (saturation analysis)")
        _print_df(sweep_df)
        sweep_df.to_csv(output_dir / "concurrency_sweep.csv", index=False)
    else:
        print("\n[NOTE] No concurrency sweep data present (only c=30 in dataset).")

    # ------------------------------------------------------------------
    # Mixed-workload endpoint (empirical counterpart to weighted aggregate)
    # ------------------------------------------------------------------
    mixed_df = mixed_workload_summary(df_raw[df_raw["language"].isin(LANGUAGES)])
    if not mixed_df.empty:
        _separator("Mixed-workload endpoint summary")
        _print_df(mixed_df)
        mixed_df.to_csv(output_dir / "mixed_workload_summary.csv", index=False)
    else:
        print("\n[NOTE] No `mixed` endpoint rows found.")

    # ------------------------------------------------------------------
    # Python multi-worker vs single-worker (appendix)
    # ------------------------------------------------------------------
    py_df = python_workers_comparison(df_raw[df_raw["connections"] == 30])
    if not py_df.empty:
        _separator("Appendix: Python 4-worker vs 1-worker (python vs python-1w)")
        _print_df(py_df)
        py_df.to_csv(output_dir / "python_workers_comparison.csv", index=False)
    else:
        print("\n[NOTE] python-1w data missing; appendix table skipped.")

    # ------------------------------------------------------------------
    # Cold-cache vs warm-cache startup sensitivity
    # ------------------------------------------------------------------
    cold_df = cold_cache_startup_comparison(df_raw[df_raw["language"].isin(LANGUAGES)])
    if not cold_df.empty:
        _separator("Cold-cache vs warm-cache startup_s")
        _print_df(cold_df)
        cold_df.to_csv(output_dir / "cold_cache_startup.csv", index=False)
    else:
        print("\n[NOTE] No cold_cache=true rows found; sensitivity skipped.")

    print(f"\nAll outputs written to {output_dir}/")


if __name__ == "__main__":
    main()
