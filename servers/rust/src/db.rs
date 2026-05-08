use sqlx::{sqlite::SqlitePoolOptions, SqlitePool};
use std::env;

pub async fn create_pool() -> SqlitePool {
    let db_path = env::var("DB_PATH").unwrap_or_else(|_| "../../data/benchmark.db".to_string());
    let url = format!("sqlite:{}", db_path);

    let pool = SqlitePoolOptions::new()
        .max_connections(1)
        .connect(&url)
        .await
        .unwrap_or_else(|e| panic!("Failed to open database {}: {}", url, e));

    // WAL mode + busy_timeout: reduces SQLITE_BUSY errors under concurrent load.
    sqlx::query("PRAGMA journal_mode=WAL")
        .execute(&pool)
        .await
        .expect("Failed to set WAL mode");
    sqlx::query("PRAGMA busy_timeout=5000")
        .execute(&pool)
        .await
        .expect("Failed to set busy_timeout");

    sqlx::query(
        "CREATE TABLE IF NOT EXISTS items (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT    NOT NULL,
            created_at TEXT    NOT NULL
        )",
    )
    .execute(&pool)
    .await
    .expect("Failed to create items table");

    tracing_or_eprintln(format!("database opened: {}", db_path));
    pool
}

fn tracing_or_eprintln(msg: String) {
    eprintln!("{}", msg);
}
