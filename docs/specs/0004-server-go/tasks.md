# 0004 — Tasks: Server Go

- [x] T1: Create `servers/go/go.mod` with module name and `modernc.org/sqlite` dependency
- [x] T2: Create `servers/go/db.go` — open DB, create table, query helpers
- [x] T3: Create `servers/go/handlers.go` — handlers for all 4 endpoints
- [x] T4: Create `servers/go/main.go` — env config, route wiring, server start
- [x] T5: `go mod tidy` to generate `go.sum`
- [x] T6: Build native binary and run server locally, verify all spec 0002 ACs (AC1–AC11) with curl — all passed
- [x] T7: Cross-compile `GOOS=linux GOARCH=arm64` via `make build-go` — exit 0, ELF ARM aarch64, 8.7 MB
