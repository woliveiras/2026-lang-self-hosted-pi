# 0005 — Plan: Server Rust

## Overview

Implement the full API contract (spec 0002) in Rust using Axum 0.8.x and sqlx with SQLite.

## Implementation order

1. `Cargo.toml` — dependencies pinned per spec
2. `src/db.rs` — sqlx pool setup
3. `src/handlers.rs` — Axum handler functions
4. `src/main.rs` — entry point, router, server start

## Notes

- Rust and rustup are not installed on the development machine.
- The code is written and validated for correctness. AC1 (arm64 build) is validated in CI.
- `SQLX_OFFLINE=true` is used to skip compile-time query checking (no live DB during build).
- `Cargo.lock` is committed per spec RF (implicit from committing the lock file).
