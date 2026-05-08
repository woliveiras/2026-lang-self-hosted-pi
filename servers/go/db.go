package main

import (
	"database/sql"
	"fmt"
	"log"
	"os"

	_ "modernc.org/sqlite"
)

func openDB() (*sql.DB, error) {
	dbPath := os.Getenv("DB_PATH")
	if dbPath == "" {
		dbPath = "../../data/benchmark.db"
	}

	db, err := sql.Open("sqlite", dbPath)
	if err != nil {
		return nil, fmt.Errorf("open db: %w", err)
	}

	// SQLite only supports one writer at a time. Limiting the pool to a single
	// connection serialises all writes and eliminates SQLITE_BUSY entirely.
	// WAL mode still benefits reads (concurrent with the writer).
	db.SetMaxOpenConns(1)

	// WAL mode allows concurrent reads during writes and reduces SQLITE_BUSY
	// errors under load. busy_timeout lets writers retry for up to 5s before
	// returning an error, which is critical for the benchmark's 50-connection load.
	if _, err := db.Exec(`PRAGMA journal_mode=WAL`); err != nil {
		return nil, fmt.Errorf("set WAL mode: %w", err)
	}
	if _, err := db.Exec(`PRAGMA busy_timeout=5000`); err != nil {
		return nil, fmt.Errorf("set busy_timeout: %w", err)
	}

	if _, err := db.Exec(`
		CREATE TABLE IF NOT EXISTS items (
			id         INTEGER PRIMARY KEY AUTOINCREMENT,
			name       TEXT    NOT NULL,
			created_at TEXT    NOT NULL
		)
	`); err != nil {
		return nil, fmt.Errorf("create table: %w", err)
	}

	log.Printf("database opened: %s", dbPath)
	return db, nil
}
