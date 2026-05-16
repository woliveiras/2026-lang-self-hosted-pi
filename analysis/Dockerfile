# Analysis reproducibility container
#
# Reproduces all tables and plots in the paper from the published
# benchmark CSV. Pin a Python 3.13 slim base.
#
# Build:
#   docker build -f analysis/Dockerfile -t lang-pi-analysis .
#
# Run (writes plots/tables into ./analysis/plots on the host):
#   docker run --rm \
#     -v "$(pwd)/data:/work/data:ro" \
#     -v "$(pwd)/analysis/plots:/work/analysis/plots" \
#     lang-pi-analysis

FROM python:3.13.1-slim-bookworm

# System deps for matplotlib font cache and scipy wheels
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
        libgomp1 \
        fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /work

COPY analysis/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --require-hashes=no -r /tmp/requirements.txt

COPY analysis /work/analysis
# data is mounted at runtime (kept out of the image so the image stays small
# and so the user always reproduces against their own data/benchmarks.csv)

ENV MPLBACKEND=Agg \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

CMD ["python", "analysis/analyze.py", "--csv", "data/benchmarks.csv", "--output-dir", "analysis/plots"]
