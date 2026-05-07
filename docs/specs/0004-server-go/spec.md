---
number: "0004"
slug: server-go
status: Draft
created: 2026-05-07
updated: 2026-05-07
owner: "@woliveiras"
depends_on: ["0001", "0002", "0003"]
blocks: ["0009"]
---

# 0004 — Server: Go

## Contexto

Go is one of the five languages under study. It is hypothesized to deliver the best
balance between throughput and RAM footprint, making it the primary comparison point
for the other implementations.

Go was chosen because it compiles to a small static binary with no external runtime,
which is relevant for resource-constrained single-board computers like the Raspberry Pi 5.

## Objetivo

Implement the full API contract (spec 0002) in Go using the standard library `net/http`
and `modernc.org/sqlite` (pure-Go SQLite driver, no CGo required).

## Não-objetivos

- Connection pooling tuning beyond stdlib defaults
- TLS or middleware beyond what spec 0002 requires
- Any endpoint beyond the four defined in spec 0002

## Requisitos funcionais

| ID | Requisito |
|---|---|
| RF1 | HTTP server using only `net/http` from the standard library (no external HTTP framework) |
| RF2 | SQLite access via `modernc.org/sqlite v1.50.0` (pure Go, no CGo) |
| RF3 | Single binary compiled with `CGO_ENABLED=0 GOARCH=arm64 GOOS=linux` |
| RF4 | All four endpoints from spec 0002 implemented |
| RF5 | `PORT` and `DB_PATH` env vars respected (spec 0002 RF4, RF5) |
| RF6 | Single-process, single goroutine pool (no custom worker pools) |
| RF7 | `go.mod` module name: `github.com/woliveiras/2026-lang-self-hosted-pi/servers/go` |

## Contratos

### Module layout

```
servers/go/
├── go.mod
├── go.sum
├── main.go         # entry point: reads env, opens DB, starts server
├── handlers.go     # HTTP handler functions
├── db.go           # DB initialization and query helpers
└── server          # compiled binary (gitignored)
```

### Build command (in Makefile)

```makefile
build-go:
	cd servers/go && CGO_ENABLED=0 GOARCH=arm64 GOOS=linux \
		go build -ldflags="-s -w" -o server .
```

### Key dependencies (`go.mod`)

```
require (
    modernc.org/sqlite v1.50.0
)
```

### Environment variables

| Variable | Default |
|---|---|
| `PORT` | `8080` |
| `DB_PATH` | `../../data/benchmark.db` |

## Critérios de aceite

All ACs from spec 0002 apply. Additional Go-specific ACs:

- [ ] AC1: Binary compiles with `CGO_ENABLED=0 GOARCH=arm64 GOOS=linux`
- [ ] AC2: `file servers/go/server` reports `ELF 64-bit LSB executable, ARM aarch64`
- [ ] AC3: Binary size is under 15 MB (uncompressed)
- [ ] AC4: Server starts and is ready to accept connections within 1 second
- [ ] AC5: No goroutine leak under 1000 sequential requests (verified with `pprof` or `go test -race`)
- [ ] AC6: All spec 0002 ACs pass when tested against this binary

## Riscos

| Risco | Probabilidade | Impacto | Mitigação |
|---|---|---|---|
| `modernc.org/sqlite` performance is measurably worse than CGo `mattn/go-sqlite3` | Média | Médio | Acceptable trade-off: CGo complicates cross-compile for arm64. Document decision. |
| Cross-compile on macOS arm64 for `GOOS=linux GOARCH=arm64` produces wrong binary | Baixa | Alto | Verify with `file` command in CI; add AC2 |
