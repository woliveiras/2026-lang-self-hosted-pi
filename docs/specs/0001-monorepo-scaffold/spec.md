---
number: "0001"
slug: monorepo-scaffold
status: Draft
created: 2026-05-07
updated: 2026-05-07
owner: "@woliveiras"
depends_on: []
blocks: ["0003", "0004", "0005", "0006", "0007", "0008", "0009"]
---

# 0001 — Monorepo Scaffold

## Contexto

The study comparing Go, Rust, Python, Node.js, and .NET on Raspberry Pi 5 requires a
reproducible build and runtime environment. Without pinned versions and a standard task
runner, results cannot be reproduced on different machines (developer macOS, Pi 5 arm64,
CI x86-64).

This spec establishes the repo skeleton: directory structure, version management (`mise`),
task runner (`make`), version-control housekeeping (`.gitignore`), and CI scaffolding.

It is a prerequisite for every other spec.

## Objetivo

Set up the complete repository scaffold so that any contributor can run
`mise install && make build-all` and get all five servers compiled on a fresh clone.

## Não-objetivos

- Implementing any server (see specs 0004–0008)
- Configuring the benchmark harness (see spec 0009)
- Collecting or storing measurement data

## Requisitos funcionais

| ID | Requisito |
|---|---|
| RF1 | `mise.toml` at repo root pins exact versions for all five language toolchains |
| RF2 | `mise.lock` committed to ensure exact reproducibility across machines |
| RF3 | `Makefile` exposes standard targets listed in the Contratos section |
| RF4 | `.gitignore` excludes compiled binaries, data files, language build artifacts, and virtual envs |
| RF5 | Directory structure follows the layout in the Contratos section |
| RF6 | `README.md` at repo root explains the project, prerequisites, and quick-start |
| RF7 | `.github/workflows/build.yml` runs `mise install` + `make build-all` on every push and PR |

## Contratos

### Language versions (`mise.toml`)

```toml
[tools]
go     = "1.26.2"
rust   = "1.95.0"
python = "3.13"
node   = "24"
dotnet = "10"
```

### Directory structure

```
2026-lang-self-hosted-pi/
├── mise.toml
├── mise.lock              # committed
├── Makefile
├── .gitignore
├── README.md
├── docs/
│   └── specs/             # spec-driven docs (this folder)
├── servers/
│   ├── go/
│   ├── rust/
│   ├── python/
│   ├── nodejs/
│   └── dotnet/
├── benchmark/
│   ├── benchmark.py       # orchestrator
│   ├── setup_db.py        # DB creation + seeding
│   └── wrk_post.lua       # wrk payload script
└── data/
    └── .gitkeep           # directory tracked; CSV and DB ignored
```

### Makefile targets

| Target | Description |
|---|---|
| `build-all` | Builds all five servers in sequence |
| `build-go` | Compiles `servers/go/` → binary at `servers/go/server` |
| `build-rust` | Compiles `servers/rust/` → binary at `servers/rust/target/release/server` |
| `build-python` | Creates `servers/python/.venv` and installs `requirements.txt` |
| `build-nodejs` | Runs `npm ci` in `servers/nodejs/` |
| `build-dotnet` | Publishes self-contained arm64 binary to `servers/dotnet/publish/` |
| `setup-db` | Runs `python3 benchmark/setup_db.py` to create + seed `data/benchmark.db` |
| `clean` | Removes all compiled artifacts and `data/benchmark.db` |
| `check-env` | Validates that `wrk`, `python3`, and all language toolchains are on `$PATH` |

### `.gitignore` minimum entries

```
# Binaries
servers/go/server
servers/rust/target/
servers/dotnet/publish/

# Python
servers/python/.venv/
__pycache__/
*.pyc

# Node
servers/nodejs/node_modules/

# Data (generated at runtime)
data/*.csv
data/*.db

# mise
.mise/
```

## Critérios de aceite

- [ ] AC1: `mise install` exits 0 on macOS (arm64) on a fresh clone
- [ ] AC2: `mise install` exits 0 on Linux (x86-64) on a fresh clone
- [ ] AC3: `make build-go` compiles and produces `servers/go/server`
- [ ] AC4: `make build-rust` compiles and produces a release binary
- [ ] AC5: `make build-python` creates `.venv` and installs all Python deps without error
- [ ] AC6: `make build-nodejs` runs `npm ci` without error
- [ ] AC7: `make build-dotnet` produces a published arm64 binary
- [ ] AC8: `make build-all` runs all five builds without error
- [ ] AC9: `make clean` removes all build artifacts and exits 0
- [ ] AC10: `make check-env` outputs a pass/fail summary for each tool and exits non-zero if any is missing
- [ ] AC11: CI workflow passes on push to `main`
- [ ] AC12: `data/*.csv` and `data/*.db` are absent from git history

## Riscos

| Risco | Probabilidade | Impacto | Mitigação |
|---|---|---|---|
| `mise` community plugin for .NET does not support `linux/arm64` | Média | Alto | Fall back to `dotnet-install.sh` in Makefile for Pi; document in README |
| `mise.lock` format changes between mise versions | Baixa | Baixo | Pin `jdx/mise-action@v2` in CI; document mise minimum version in README |
| Cross-compile from x86-64 to arm64 fails for .NET | Média | Médio | Use `dotnet publish -r linux-arm64 --self-contained`; verify in CI with emulation or skip arm64 build in CI |
