# 0003 — Plan: SQLite Setup

## Overview

Provide `benchmark/setup_db.py` — an idempotent Python script that creates and seeds
the shared `data/benchmark.db` SQLite database with exactly 1000 rows.

## Implementation order

1. Write `benchmark/setup_db.py` with CLI arg parsing, schema creation, and seeding
2. Wire `make setup-db` (already in Makefile from spec 0001)
3. Verify all ACs locally

## Files to create

| File | Purpose |
|---|---|
| `benchmark/setup_db.py` | DB creation + seeding script |

## Notes

- Uses only stdlib (`sqlite3`, `argparse`, `pathlib`) — no extra dependencies
- Drop-and-recreate is the idempotency strategy (simpler than diff + patch)
- `data/` directory is created if missing (RF5 mitigation)
