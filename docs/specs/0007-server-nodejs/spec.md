---
number: "0007"
slug: server-nodejs
status: Draft
created: 2026-05-07
updated: 2026-05-07
owner: "@woliveiras"
depends_on: ["0001", "0002", "0003"]
blocks: ["0009"]
---

# 0007 — Server: Node.js

## Contexto

Node.js is one of the five languages under study. It is widely used for web services
and is frequently considered for IoT and edge deployments. Node.js 24 LTS is the
current long-term support release as of 2026.

The study uses Fastify (v5) instead of Express because Fastify is significantly faster
and represents the current best practice for Node.js HTTP services. Using a slow
framework would conflate framework overhead with language overhead.

## Objetivo

Implement the full API contract (spec 0002) in Node.js 24 using Fastify 5.x as the
HTTP framework and `better-sqlite3` for synchronous SQLite access.

## Não-objetivos

- Clustering or worker threads (single-process required)
- Using `express` or other frameworks
- Async SQLite drivers; `better-sqlite3` synchronous API is used for simplicity

## Requisitos funcionais

| ID | Requisito |
|---|---|
| RF1 | HTTP server using Fastify 5.8.5 |
| RF2 | SQLite access via `better-sqlite3` (synchronous API) |
| RF3 | Single Node.js process (no `cluster` module, no worker threads) |
| RF4 | All four endpoints from spec 0002 implemented |
| RF5 | `PORT` and `DB_PATH` env vars respected (spec 0002 RF4, RF5) |
| RF6 | `package.json` with `"type": "module"` (ESM) and `"engines": {"node": ">=24"}` |
| RF7 | `package-lock.json` committed for exact reproducibility |

## Contratos

### Module layout

```
servers/nodejs/
├── package.json
├── package-lock.json   # committed
├── server.js           # Fastify app + startup
└── node_modules/       # gitignored
```

### Build command (in Makefile)

```makefile
build-nodejs:
	cd servers/nodejs && npm ci
```

### Run command

```bash
DB_PATH=../../data/benchmark.db PORT=8080 node servers/nodejs/server.js
```

### Key dependencies (`package.json`)

```json
{
  "dependencies": {
    "fastify": "5.8.5",
    "better-sqlite3": "^11.0.0"
  }
}
```

### Environment variables

| Variable | Default |
|---|---|
| `PORT` | `8080` |
| `DB_PATH` | `../../data/benchmark.db` |

## Critérios de aceite

All ACs from spec 0002 apply. Additional Node.js-specific ACs:

- [ ] AC1: `npm ci` exits 0 with no postinstall build errors from `better-sqlite3` native addon
- [ ] AC2: Server is a single process (no cluster workers confirmed via `ps`)
- [ ] AC3: Server starts and is ready to accept connections within 2 seconds
- [ ] AC4: All spec 0002 ACs pass when tested against this server

## Riscos

| Risco | Probabilidade | Impacto | Mitigação |
|---|---|---|---|
| `better-sqlite3` native addon fails to compile on `linux/arm64` | Média | Alto | Pre-build binaries are shipped for arm64; `npm ci` should handle it. Document fallback: `npm rebuild`. |
| ESM + Fastify v5 has known compatibility issues | Baixa | Médio | Fastify 5 supports ESM natively; verified in official docs |
| Node.js 24 drops a dependency API used by Fastify 5 | Baixa | Baixo | Pin exact Fastify version; test on Node 24 in CI |
