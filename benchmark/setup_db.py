#!/usr/bin/env python3
"""
setup_db.py — Create and seed the benchmark SQLite database.

Usage:
    python3 benchmark/setup_db.py [--db-path PATH]

Creates the `items` table and inserts exactly 1000 rows with sequential names
(item-001 … item-1000). Idempotent: drops and recreates the table on each run.
"""

import argparse
import sqlite3
from pathlib import Path


def setup(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)

    con = sqlite3.connect(db_path)
    try:
        cur = con.cursor()

        cur.executescript("""
            DROP TABLE IF EXISTS items;
            CREATE TABLE items (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                name       TEXT    NOT NULL,
                created_at TEXT    NOT NULL
            );
        """)

        rows = [
            (f"item-{i:03d}", "2026-01-01T00:00:00Z")
            for i in range(1, 1001)
        ]
        cur.executemany(
            "INSERT INTO items (name, created_at) VALUES (?, ?)", rows
        )
        con.commit()
    finally:
        con.close()

    print(f"Seeded 1000 rows into {db_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create and seed benchmark.db")
    parser.add_argument(
        "--db-path",
        default="data/benchmark.db",
        help="Path to the SQLite database file (default: data/benchmark.db)",
    )
    args = parser.parse_args()
    setup(Path(args.db_path))


if __name__ == "__main__":
    main()
