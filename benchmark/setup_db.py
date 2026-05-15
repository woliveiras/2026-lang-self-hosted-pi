#!/usr/bin/env python3
"""
setup_db.py — Create and seed the benchmark SQLite database.

Usage:
    python3 benchmark/setup_db.py [--db-path PATH] [--max-retries N]

Creates the `items` table and inserts exactly 1000 rows with sequential names
(item-001 … item-1000). Idempotent: drops and recreates the table on each run.

Retries on `database is locked` errors (with backoff) because the previous
server process may still be releasing file locks at the moment of reseed.
"""

import argparse
import sqlite3
import sys
import time
from pathlib import Path


def _seed_once(db_path: Path, num_rows: int = 1000) -> None:
    con = sqlite3.connect(db_path, timeout=10.0)
    try:
        cur = con.cursor()
        cur.execute("PRAGMA busy_timeout = 10000")  # 10s, in addition to connect timeout
        cur.executescript("""
            DROP TABLE IF EXISTS items;
            CREATE TABLE items (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                name       TEXT    NOT NULL,
                created_at TEXT    NOT NULL
            );
        """)

        # Insert in batches of 1000 to avoid excessive memory for large seed pools
        batch_size = 1000
        for start in range(1, num_rows + 1, batch_size):
            end = min(start + batch_size, num_rows + 1)
            rows = [
                (f"item-{i:06d}", "2026-01-01T00:00:00Z")
                for i in range(start, end)
            ]
            cur.executemany(
                "INSERT INTO items (name, created_at) VALUES (?, ?)", rows
            )
        con.commit()
        # Force WAL checkpoint so workers don't stall on large WAL file
        if num_rows > 1000:
            cur.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        con.close()


def setup(db_path: Path, max_retries: int = 5, num_rows: int = 1000) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)

    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            _seed_once(db_path, num_rows=num_rows)
            print(f"Seeded {num_rows} rows into {db_path}")
            return
        except sqlite3.OperationalError as exc:
            msg = str(exc).lower()
            if "locked" not in msg and "busy" not in msg:
                raise
            last_exc = exc
            backoff_s = 0.5 * (2 ** (attempt - 1))  # 0.5, 1, 2, 4, 8
            print(
                f"[setup_db] attempt {attempt}/{max_retries} failed "
                f"({exc}); retrying in {backoff_s:.1f}s",
                file=sys.stderr, flush=True,
            )
            time.sleep(backoff_s)

    assert last_exc is not None
    raise last_exc


def main() -> None:
    parser = argparse.ArgumentParser(description="Create and seed benchmark.db")
    parser.add_argument(
        "--db-path",
        default="data/benchmark.db",
        help="Path to the SQLite database file (default: data/benchmark.db)",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=5,
        help="Maximum retries on 'database is locked' (default: 5)",
    )
    parser.add_argument(
        "--rows",
        type=int,
        default=1000,
        help="Number of rows to seed (default: 1000). "
             "Use 100000 for DELETE benchmarks to avoid 404 contamination.",
    )
    args = parser.parse_args()
    setup(Path(args.db_path), max_retries=args.max_retries, num_rows=args.rows)


if __name__ == "__main__":
    main()
