# 0003 — Tasks: SQLite Setup

- [x] T1: Create `benchmark/setup_db.py` with `--db-path` arg, table creation, and 1000-row seeding
- [x] T2: Verify AC1 — run on non-existent path, confirm file created with 1000 rows
- [x] T3: Verify AC2 — run a second time, confirm exactly 1000 rows (idempotent reset)
- [x] T4: Verify AC3 — `SELECT COUNT(*) FROM items` returns 1000
- [x] T5: Verify AC4 — `SELECT name FROM items WHERE id = 1` returns `item-001`
- [x] T6: Verify AC5 — `SELECT name FROM items WHERE id = 1000` returns `item-1000`
- [x] T7: Verify AC6 — script exits 0 and prints "Seeded 1000 rows"
- [x] T8: Verify AC7 — `make setup-db` exits 0
