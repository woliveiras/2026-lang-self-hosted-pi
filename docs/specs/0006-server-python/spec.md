---
number: "0006"
slug: server-python
status: Draft
created: 2026-05-07
updated: 2026-05-07
owner: "@woliveiras"
depends_on: ["0001", "0002", "0003"]
blocks: ["0009"]
---

# 0006 — Server: Python

## Contexto

Python is one of the five languages under study. It is expected to have the highest
RAM footprint and lowest throughput among the five, serving as the lower bound for
performance comparison. Including Python also increases the study's relevance to the
large community of Python developers interested in deploying services on edge hardware.

Python 3.13 includes a free-threaded interpreter (PEP 703) as an experimental feature,
but this study uses the default GIL-enabled build to represent typical deployments.

## Objetivo

Implement the full API contract (spec 0002) in Python using FastAPI 0.136.x as the
HTTP framework, granian as the ASGI server, and the built-in `sqlite3` module for
database access.

## Não-objetivos

- Using async SQLite drivers (aiosqlite); the built-in `sqlite3` is used for simplicity
- Multi-worker granian (`--workers N`); single worker required for fair comparison
- Free-threaded Python 3.13t experimental build
- Using uvicorn; granian is the chosen ASGI server (see study design for rationale)

## Requisitos funcionais

| ID | Requisito |
|---|---|
| RF1 | HTTP server using FastAPI 0.136.1 + granian (latest) |
| RF2 | SQLite access via Python built-in `sqlite3` module |
| RF3 | Single granian worker (`--workers 1`) — no forking |
| RF4 | All four endpoints from spec 0002 implemented |
| RF5 | `PORT` and `DB_PATH` env vars respected (spec 0002 RF4, RF5) |
| RF6 | Virtual environment at `servers/python/.venv` (created by `make build-python`) |
| RF7 | `requirements.txt` pins exact versions of all dependencies |

## Contratos

### Module layout

```
servers/python/
├── requirements.txt    # pinned deps
├── main.py             # FastAPI app + uvicorn entrypoint
└── .venv/              # gitignored
```

### Build command (in Makefile)

```makefile
build-python:
	cd servers/python && python3 -m venv .venv && \
		.venv/bin/pip install --quiet -r requirements.txt
```

### Run command

```bash
DB_PATH=../../data/benchmark.db PORT=8080 \
  servers/python/.venv/bin/granian --interface asgi \
  --host 0.0.0.0 --port "$PORT" --workers 1 main:app
```

### Key dependencies (`requirements.txt`)

```
fastapi==0.136.1
granian
```

### Environment variables

| Variable | Default |
|---|---|
| `PORT` | `8080` |
| `DB_PATH` | `../../data/benchmark.db` |

## Critérios de aceite

All ACs from spec 0002 apply. Additional Python-specific ACs:

- [ ] AC1: `make build-python` creates `.venv` and installs all deps without error
- [ ] AC2: Server is a single process (`--workers 1`) confirmed via `ps`
- [ ] AC3: Server starts and is ready to accept connections within 3 seconds
- [ ] AC4: No `sqlite3.OperationalError` under 1000 sequential requests
- [ ] AC5: All spec 0002 ACs pass when tested against this server

## Riscos

| Risco | Probabilidade | Impacto | Mitigação |
|---|---|---|---|
| `sqlite3` connection not thread-safe under async handlers | Média | Médio | Use `check_same_thread=False` and a per-request connection, or `run_in_executor` |
| granian arm64 binary not available as a pre-built wheel | Média | Médio | granian has `linux/aarch64` wheels on PyPI; `pip install granian` should work; fallback: build from source with Rust toolchain available via mise |
| FastAPI 0.136 drops a dependency that changes behavior | Baixa | Baixo | Pin exact version in requirements.txt |
