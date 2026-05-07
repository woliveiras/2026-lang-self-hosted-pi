---
number: "0005"
slug: server-rust
status: Draft
created: 2026-05-07
updated: 2026-05-07
owner: "@woliveiras"
depends_on: ["0001", "0002", "0003"]
blocks: ["0009"]
---

# 0005 — Server: Rust

## Contexto

Rust is one of the five languages under study. It is expected to achieve the lowest
memory footprint and highest raw throughput due to its zero-cost abstractions and
absence of a garbage collector. Its inclusion allows the study to establish an upper
bound on what is achievable on the Pi 5.

## Objetivo

Implement the full API contract (spec 0002) in Rust using Axum 0.8.x as the HTTP
framework and `sqlx` with the SQLite feature for database access.

## Não-objetivos

- Custom allocators or other performance micro-optimizations
- Async connection pooling beyond sqlx defaults
- Any endpoint beyond the four defined in spec 0002

## Requisitos funcionais

| ID | Requisito |
|---|---|
| RF1 | HTTP server using Axum 0.8.9 |
| RF2 | Async runtime: Tokio (pulled transitively by Axum) |
| RF3 | SQLite access via `sqlx` with `sqlite` feature and `runtime-tokio` |
| RF4 | All four endpoints from spec 0002 implemented |
| RF5 | `PORT` and `DB_PATH` env vars respected (spec 0002 RF4, RF5) |
| RF6 | Single-process (default Tokio multi-thread runtime is acceptable) |
| RF7 | Binary compiled with `--target aarch64-unknown-linux-gnu` for Pi deployment |

## Contratos

### Module layout

```
servers/rust/
├── Cargo.toml
├── Cargo.lock          # committed
├── src/
│   ├── main.rs         # entry point: reads env, opens DB, starts server
│   ├── handlers.rs     # Axum handler functions
│   └── db.rs           # sqlx pool setup and query helpers
└── target/             # gitignored
```

### Build command (in Makefile)

```makefile
build-rust:
	cd servers/rust && cargo build --release \
		--target aarch64-unknown-linux-gnu
```

### Key dependencies (`Cargo.toml`)

```toml
[dependencies]
axum      = "0.8.9"
tokio     = { version = "1", features = ["full"] }
sqlx      = { version = "0.8", features = ["sqlite", "runtime-tokio"] }
serde     = { version = "1", features = ["derive"] }
serde_json = "1"
```

### Environment variables

| Variable | Default |
|---|---|
| `PORT` | `8080` |
| `DB_PATH` | `../../data/benchmark.db` |

## Critérios de aceite

All ACs from spec 0002 apply. Additional Rust-specific ACs:

- [ ] AC1: `cargo build --release --target aarch64-unknown-linux-gnu` exits 0
- [ ] AC2: `file` reports the binary as `ELF 64-bit LSB executable, ARM aarch64`
- [ ] AC3: Binary size is under 20 MB (uncompressed, release build)
- [ ] AC4: Server starts and is ready to accept connections within 2 seconds
- [ ] AC5: `cargo test` passes (unit tests for handler logic)
- [ ] AC6: All spec 0002 ACs pass when tested against this binary

## Riscos

| Risco | Probabilidade | Impacto | Mitigação |
|---|---|---|---|
| Cross-linker `aarch64-unknown-linux-gnu` not available in CI | Média | Médio | Install `gcc-aarch64-linux-gnu` in CI; document in README |
| `sqlx` compile-time query checking requires a live DB file | Média | Baixo | Use `SQLX_OFFLINE=true` with committed `sqlx-data.json` |
| Axum API changes between 0.7 and 0.8 cause confusion | Baixa | Baixo | Pin exact version in `Cargo.toml`; 0.8.9 confirmed current |
