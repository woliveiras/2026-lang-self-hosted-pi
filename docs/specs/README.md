# Specs — Index

All specs in this repository are listed here.
Numbering is immutable: once a number is assigned it is never reused.

## Status legend

| Status | Meaning |
|---|---|
| Draft | Being written — safe to change freely |
| Approved | Contract locked — ACs are binary — work can start |
| In Progress | At least one PR open implementing it |
| Implemented | All ACs verified, PRs merged |
| Deprecated | Superseded — kept for history |

## Dependency order

```
0001 ──────────────────────────────────────────── scaffold
0002 ──────────────────────────────────────────── api-contract
0003 (depends 0001, 0002) ─────────────────────── sqlite-setup
0004–0008 (depend 0001, 0002, 0003) ───────────── servers (5×)
0009 (depends 0001, 0004–0008) ────────────────── benchmark-harness
```

---

## Infrastructure

| # | Spec | Status | Depends on | Blocks |
|---|---|---|---|---|
| [0001](./0001-monorepo-scaffold/spec.md) | Monorepo Scaffold | Implemented | — | 0003–0009 |
| [0002](./0002-api-contract/spec.md) | API Contract | Implemented | — | 0003–0009 |
| [0003](./0003-sqlite-setup/spec.md) | SQLite Setup | Implemented | 0001, 0002 | 0004–0009 |

## Server Implementations

| # | Spec | Status | Depends on | Blocks |
|---|---|---|---|---|
| [0004](./0004-server-go/spec.md) | Server: Go | Implemented | 0001, 0002, 0003 | 0009 |
| [0005](./0005-server-rust/spec.md) | Server: Rust | In Progress | 0001, 0002, 0003 | 0009 |
| [0006](./0006-server-python/spec.md) | Server: Python | Implemented | 0001, 0002, 0003 | 0009 |
| [0007](./0007-server-nodejs/spec.md) | Server: Node.js | Implemented | 0001, 0002, 0003 | 0009 |
| [0008](./0008-server-dotnet/spec.md) | Server: .NET | In Progress | 0001, 0002, 0003 | 0009 |

## Benchmark

| # | Spec | Status | Depends on | Blocks |
|---|---|---|---|---|
| [0009](./0009-benchmark-harness/spec.md) | Benchmark Harness | Implemented | 0001, 0004–0008 | — |
