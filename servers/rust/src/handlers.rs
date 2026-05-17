use axum::{
    extract::{Path, State},
    http::StatusCode,
    response::IntoResponse,
    Json,
};
use serde::{Deserialize, Serialize};
use std::time::{SystemTime, UNIX_EPOCH};
use sqlx::SqlitePool;

#[derive(Debug, Serialize, sqlx::FromRow)]
pub struct Item {
    pub id: i64,
    pub name: String,
    pub created_at: String,
}

#[derive(Debug, Deserialize)]
pub struct CreateItemBody {
    pub name: Option<String>,
}

#[derive(Debug, Serialize)]
struct ErrorBody {
    error: String,
}

fn error_response(status: StatusCode, msg: &str) -> impl IntoResponse {
    (status, Json(ErrorBody { error: msg.to_string() }))
}

fn utc_now() -> String {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs();
    let (y, mo, d, h, mi, s) = secs_to_ymdhms(secs);
    format!("{:04}-{:02}-{:02}T{:02}:{:02}:{:02}Z", y, mo, d, h, mi, s)
}

fn secs_to_ymdhms(mut secs: u64) -> (u64, u64, u64, u64, u64, u64) {
    let s = secs % 60; secs /= 60;
    let mi = secs % 60; secs /= 60;
    let h = secs % 24; secs /= 24;
    // days since 1970-01-01
    let mut days = secs;
    let mut y = 1970u64;
    loop {
        let dy = if is_leap(y) { 366 } else { 365 };
        if days < dy { break; }
        days -= dy;
        y += 1;
    }
    let months = [31u64, if is_leap(y) { 29 } else { 28 }, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    let mut mo = 1u64;
    for dm in &months {
        if days < *dm { break; }
        days -= dm;
        mo += 1;
    }
    (y, mo, days + 1, h, mi, s)
}

fn is_leap(y: u64) -> bool {
    (y % 4 == 0 && y % 100 != 0) || y % 400 == 0
}

// GET /items
pub async fn list_items(State(pool): State<SqlitePool>) -> impl IntoResponse {
    let items: Vec<Item> = sqlx::query_as("SELECT id, name, created_at FROM items ORDER BY id ASC")
        .fetch_all(&pool)
        .await
        .unwrap_or_default();
    (StatusCode::OK, Json(items))
}

// GET /items/:id
pub async fn get_item(
    State(pool): State<SqlitePool>,
    Path(id): Path<i64>,
) -> impl IntoResponse {
    let result: Option<Item> =
        sqlx::query_as("SELECT id, name, created_at FROM items WHERE id = ?")
            .bind(id)
            .fetch_optional(&pool)
            .await
            .unwrap_or(None);

    match result {
        Some(item) => (StatusCode::OK, Json(serde_json::to_value(item).unwrap())).into_response(),
        None => error_response(StatusCode::NOT_FOUND, "not found").into_response(),
    }
}

// POST /items
pub async fn create_item(
    State(pool): State<SqlitePool>,
    Json(body): Json<CreateItemBody>,
) -> impl IntoResponse {
    let name = match body.name.filter(|n| !n.trim().is_empty()) {
        Some(n) => n,
        None => return error_response(StatusCode::BAD_REQUEST, "name is required").into_response(),
    };

    let created_at = utc_now();

    let result = sqlx::query("INSERT INTO items (name, created_at) VALUES (?, ?)")
        .bind(&name)
        .bind(&created_at)
        .execute(&pool)
        .await;

    match result {
        Ok(r) => {
            let item = Item {
                id: r.last_insert_rowid(),
                name,
                created_at,
            };
            (StatusCode::CREATED, Json(serde_json::to_value(item).unwrap())).into_response()
        }
        Err(_) => error_response(StatusCode::INTERNAL_SERVER_ERROR, "insert failed").into_response(),
    }
}

// DELETE /items/:id
pub async fn delete_item(
    State(pool): State<SqlitePool>,
    Path(id): Path<i64>,
) -> impl IntoResponse {
    let result = sqlx::query("DELETE FROM items WHERE id = ?")
        .bind(id)
        .execute(&pool)
        .await;

    match result {
        Ok(r) if r.rows_affected() > 0 => StatusCode::NO_CONTENT.into_response(),
        Ok(_) => error_response(StatusCode::NOT_FOUND, "not found").into_response(),
        Err(_) => error_response(StatusCode::INTERNAL_SERVER_ERROR, "delete failed").into_response(),
    }
}

// PUT /items/:id
pub async fn update_item(
    State(pool): State<SqlitePool>,
    Path(id): Path<i64>,
    Json(body): Json<CreateItemBody>,
) -> impl IntoResponse {
    let name = match body.name.filter(|n| !n.trim().is_empty()) {
        Some(n) => n,
        None => return error_response(StatusCode::BAD_REQUEST, "name is required").into_response(),
    };

    let result = sqlx::query("UPDATE items SET name = ? WHERE id = ?")
        .bind(&name)
        .bind(id)
        .execute(&pool)
        .await;

    match result {
        Ok(r) if r.rows_affected() > 0 => {
            let item: Option<Item> =
                sqlx::query_as("SELECT id, name, created_at FROM items WHERE id = ?")
                    .bind(id)
                    .fetch_optional(&pool)
                    .await
                    .unwrap_or(None);
            match item {
                Some(item) => (StatusCode::OK, Json(serde_json::to_value(item).unwrap())).into_response(),
                None => error_response(StatusCode::INTERNAL_SERVER_ERROR, "query failed").into_response(),
            }
        }
        Ok(_) => error_response(StatusCode::NOT_FOUND, "not found").into_response(),
        Err(_) => error_response(StatusCode::INTERNAL_SERVER_ERROR, "update failed").into_response(),
    }
}

// GET /debug/heap — Rust has no stdlib heap profiler, so we dump the
// allocator-relevant fields of /proc/self/status as JSON. Reviewers wanting
// allocator-level detail must rebuild with a profiling allocator (e.g. dhat
// or jemalloc-ctl); that would change every benchmark number and is therefore
// not enabled in measured runs.
pub async fn debug_heap() -> impl IntoResponse {
    let dir = std::env::var("HEAP_PROFILE_DIR").unwrap_or_else(|_| "/tmp".to_string());
    let ts = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    let pid = std::process::id();
    let path = format!("{}/rust-{}-{}.json", dir, pid, ts);

    let status = std::fs::read_to_string("/proc/self/status").unwrap_or_default();
    let mut map = serde_json::Map::new();
    map.insert("language".into(), serde_json::Value::from("rust"));
    map.insert("pid".into(), serde_json::Value::from(pid));
    for line in status.lines() {
        if let Some((key, value)) = line.split_once(':') {
            let key = key.trim();
            // Keep memory/threads-related fields.
            if matches!(
                key,
                "VmPeak" | "VmSize" | "VmLck" | "VmPin" | "VmHWM" | "VmRSS"
                | "RssAnon" | "RssFile" | "RssShmem" | "VmData" | "VmStk"
                | "VmExe" | "VmLib" | "VmPTE" | "VmSwap" | "Threads"
            ) {
                map.insert(key.to_string(), serde_json::Value::from(value.trim()));
            }
        }
    }
    let dump = serde_json::Value::Object(map);
    if let Ok(text) = serde_json::to_string_pretty(&dump) {
        let _ = std::fs::write(&path, text);
    }

    #[derive(Serialize)]
    struct HeapResult<'a> {
        path: &'a str,
        language: &'a str,
    }
    (StatusCode::OK, Json(HeapResult { path: &path, language: "rust" })).into_response()
}
