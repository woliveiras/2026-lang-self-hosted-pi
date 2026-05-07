# 0004 — Plan: Server Go

## Overview

Implement the full API contract (spec 0002) in Go using `net/http` and `modernc.org/sqlite`.

## Implementation order

1. `go.mod` + `go.sum` — module and dependency declarations
2. `db.go` — DB open helper and query functions
3. `handlers.go` — HTTP handler functions (one per endpoint)
4. `main.go` — entry point: env config, DB open, route registration, server start
5. Verify local build (`GOOS=darwin`) and all spec 0002 ACs
6. Verify cross-compile (`GOOS=linux GOARCH=arm64`) via `make build-go`

## Notes

- Local dev/test build uses native `GOOS=darwin GOARCH=arm64` to allow running the server for AC validation.
- The Makefile `build-go` target cross-compiles for `linux/arm64` (Pi deployment).
- `modernc.org/sqlite` is pure Go — no CGo, no system SQLite required.
