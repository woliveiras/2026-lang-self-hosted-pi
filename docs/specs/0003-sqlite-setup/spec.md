---
number: "0003"
slug: sqlite-setup
status: Draft
created: 2026-05-07
updated: 2026-05-07
owner: "@woliveiras"
depends_on: ["0001", "0002"]
blocks: ["0004", "0005", "0006", "0007", "0008", "0009"]
---

# 0003 — SQLite Setup

## Contexto

All five servers share the same SQLite database file (`data/benchmark.db`).
The database must be created and pre-populated with exactly 1000 rows before any
benchmark run. If the pre-population is inconsistent, servers start from different
data states and the measurements are not comparable.

The benchmark harness (spec 0009) also re-seeds the database between runs, so the
setup script must be idempotent and fast.

## Objetivo

Provide a Python script (`benchmark/setup_db.py`) that creates the `items` table and
inserts exactly 1000 rows into `data/benchmark.db`, idempotently, in under 5 seconds.

## Não-objetivos

- Migrating schema changes (this is a research prototype, not a production app)
- Generating random item names (sequential `item-001` … `item-1000` is sufficient)
- Seeding data for any language-specific test beyond the shared benchmark database

## Requisitos funcionais

| ID | Requisito |
|---|---|
| RF1 | Script accepts `--db-path` argument (default: `data/benchmark.db` relative to repo root) |
| RF2 | Script creates the `items` table if it does not exist (schema from spec 0002) |
| RF3 | If the table already has rows, script drops and recreates it (idempotent reset) |
| RF4 | Script inserts exactly 1000 rows with sequential names `item-001` … `item-1000` |
| RF5 | `created_at` for all seed rows is fixed to `2026-01-01T00:00:00Z` |
| RF6 | Script prints the number of inserted rows and exits 0 on success |
| RF7 | `make setup-db` invokes the script |

## Contratos

### Schema (same as spec 0002)

```sql
CREATE TABLE IF NOT EXISTS items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT    NOT NULL,
    created_at TEXT    NOT NULL
);
```

### Seed rows

```
id | name       | created_at
---+------------+------------------------
1  | item-001   | 2026-01-01T00:00:00Z
2  | item-002   | 2026-01-01T00:00:00Z
…
1000 | item-1000 | 2026-01-01T00:00:00Z
```

### CLI interface

```
python3 benchmark/setup_db.py [--db-path PATH]
```

Output:
```
Seeded 1000 rows into data/benchmark.db
```

### Invocation via make

```makefile
setup-db:
	python3 benchmark/setup_db.py
```

## Critérios de aceite

- [ ] AC1: Running the script on a non-existent path creates the file and inserts 1000 rows
- [ ] AC2: Running the script a second time on an existing database resets it to exactly 1000 rows
- [ ] AC3: After running the script, `SELECT COUNT(*) FROM items` returns `1000`
- [ ] AC4: After running the script, `SELECT name FROM items WHERE id = 1` returns `item-001`
- [ ] AC5: After running the script, `SELECT name FROM items WHERE id = 1000` returns `item-1000`
- [ ] AC6: Script exits 0 and prints the "Seeded 1000 rows" message
- [ ] AC7: `make setup-db` invokes the script and exits 0
- [ ] AC8: Script completes in under 5 seconds on the Pi 5

## Riscos

| Risco | Probabilidade | Impacto | Mitigação |
|---|---|---|---|
| Race condition if harness runs setup while a server holds the DB open | Baixa | Médio | Harness stops all servers before calling setup (spec 0009 RF2) |
| `data/` directory does not exist | Baixa | Baixo | Script creates parent directories with `mkdir -p` |
