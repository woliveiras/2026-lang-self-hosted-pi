# 0004 — Tasks: Server Go

- [ ] T1: Create `servers/go/go.mod` with module name and `modernc.org/sqlite` dependency
- [ ] T2: Create `servers/go/db.go` — open DB, create table, query helpers
- [ ] T3: Create `servers/go/handlers.go` — handlers for all 4 endpoints
- [ ] T4: Create `servers/go/main.go` — env config, route wiring, server start
- [ ] T5: `go mod tidy` to generate `go.sum`
- [ ] T6: Build native binary and run server locally, verify all spec 0002 ACs (AC1–AC11) with curl
- [ ] T7: Cross-compile `GOOS=linux GOARCH=arm64` via `make build-go`, verify exit 0
