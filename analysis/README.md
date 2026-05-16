# Analysis reproducibility container

This directory ships a minimal container that reproduces every table
and plot in the paper from the published `data/benchmarks.csv`.

## Why only the analysis is containerised

The benchmark harness (`benchmark/`) drives a Raspberry Pi 5 via SSH
and reads PMIC counters through `vcgencmd`, so it cannot run inside a
container. The five server implementations (`servers/`) are meant to
run natively on the Pi as part of the measurement protocol, again not
inside containers. The reproducibility surface that genuinely benefits
from containerisation is the statistical analysis: deterministic
Python/pandas/scipy/matplotlib versions, deterministic plot output.

## Usage

Build:

```sh
docker build -f analysis/Dockerfile -t lang-pi-analysis .
```

Run (mounts the published CSV read-only and writes plots/tables back
to the host):

```sh
docker run --rm \
  -v "$(pwd)/data:/work/data:ro" \
  -v "$(pwd)/analysis/plots:/work/analysis/plots" \
  lang-pi-analysis
```

The container regenerates the contents of `analysis/plots/` from
`data/benchmarks.csv`. After the run, `git status` should show only
formatting-level diffs against the committed plots.

## Pinned versions

See `requirements.txt`. Versions are pinned to the set used to produce
the paper's tables and figures.
