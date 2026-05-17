import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

DB_PATH = os.environ.get("DB_PATH", "../../data/benchmark.db")

# Heap profiling (PROFILE_HEAP=1). Start tracemalloc as early as possible
# so allocations during startup are captured. Defaults: off (zero overhead).
_HEAP_PROFILE_ENABLED = os.environ.get("PROFILE_HEAP") == "1"
_HEAP_PROFILE_DIR = os.environ.get("HEAP_PROFILE_DIR", "/tmp")
if _HEAP_PROFILE_ENABLED:
    import tracemalloc
    tracemalloc.start(25)  # capture up to 25 frames per allocation

app = FastAPI()


@app.get("/debug/heap")
def debug_heap():
    """Dump a tracemalloc snapshot to disk and return the path.

    Only available when the server is started with PROFILE_HEAP=1.
    Returns 404 otherwise so it does not advertise itself in production.
    """
    if not _HEAP_PROFILE_ENABLED:
        raise HTTPException(status_code=404, detail="not found")
    import tracemalloc as _tm
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = os.path.join(_HEAP_PROFILE_DIR, f"python-{os.getpid()}-{ts}.tracemalloc")
    snap = _tm.take_snapshot()
    snap.dump(path)
    return {"path": path, "language": "python"}


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    # WAL mode + busy_timeout: reduces SQLITE_BUSY errors under concurrent load.
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS items (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT    NOT NULL,
            created_at TEXT    NOT NULL
        )
    """)
    conn.commit()
    return conn


@contextmanager
def db():
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


class CreateItemRequest(BaseModel):
    name: str | None = None


@app.get("/items")
def list_items():
    with db() as conn:
        rows = conn.execute(
            "SELECT id, name, created_at FROM items ORDER BY id ASC"
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/items/{item_id}")
def get_item(item_id: int):
    with db() as conn:
        row = conn.execute(
            "SELECT id, name, created_at FROM items WHERE id = ?", (item_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="not found")
    return dict(row)


@app.post("/items", status_code=201)
def create_item(body: CreateItemRequest):
    name = (body.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="name is required")
    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO items (name, created_at) VALUES (?, ?)", (name, created_at)
        )
        item_id = cur.lastrowid
    return {"id": item_id, "name": name, "created_at": created_at}


@app.delete("/items/{item_id}", status_code=204)
def delete_item(item_id: int):
    with db() as conn:
        cur = conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="not found")
    return Response(status_code=204)


@app.put("/items/{item_id}")
def update_item(item_id: int, body: CreateItemRequest):
    name = (body.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="name is required")
    with db() as conn:
        cur = conn.execute(
            "UPDATE items SET name = ? WHERE id = ?", (name, item_id)
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="not found")
        row = conn.execute(
            "SELECT id, name, created_at FROM items WHERE id = ?", (item_id,)
        ).fetchone()
    return dict(row)


# Override HTTPException handler to return {"error": "..."} instead of {"detail": "..."}
@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"error": exc.detail})
