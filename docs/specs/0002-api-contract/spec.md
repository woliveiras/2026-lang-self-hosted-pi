---
number: "0002"
slug: api-contract
status: Implemented
created: 2026-05-07
updated: 2026-05-13
owner: "@woliveiras"
depends_on: []
blocks: ["0003", "0004", "0005", "0006", "0007", "0008", "0009"]
---

# 0002 — API Contract

## Context

All five server implementations (Go, Rust, Python, Node.js, .NET) must expose **identical**
HTTP behavior. Any behavioral divergence makes the benchmark measurements incomparable and
invalidates the study's conclusions.

This spec defines the single API contract all servers must satisfy. It is language-agnostic.
Implementation details are in specs 0004–0008.

## Goal

Define the complete HTTP API contract — endpoints, request/response shapes, status codes,
error format, and runtime configuration — that all five servers must implement exactly.

## Non-goals

- How each language implements the logic internally
- Authentication, rate limiting, or production hardening
- Pagination or filtering of the item list
- Any endpoint beyond the five defined below

## Functional requirements

| ID | Requirement |
|---|---|
| RF1 | Five endpoints: `GET /items`, `GET /items/:id`, `POST /items`, `PUT /items/:id`, `DELETE /items/:id` |
| RF2 | All responses (except 204) carry `Content-Type: application/json` |
| RF3 | 404 and 400 errors return a JSON body `{"error": "<message>"}` |
| RF4 | Server binds to `0.0.0.0` on the port from the `PORT` environment variable (default `8080`) |
| RF5 | Server opens the SQLite database at the path from the `DB_PATH` environment variable (default `../../data/benchmark.db` relative to the server binary) |
| RF6 | The server must be single-process (no forking, no multi-worker) to ensure fair comparison |
| RF7 | Startup must not pre-load all rows into memory; every request queries the live database |

## Contracts

### Data model

```sql
CREATE TABLE IF NOT EXISTS items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT    NOT NULL,
    created_at TEXT    NOT NULL   -- ISO-8601 UTC: "2026-01-01T00:00:00Z"
);
```

JSON representation of an item:

```json
{
  "id": 1,
  "name": "item-001",
  "created_at": "2026-01-01T00:00:00Z"
}
```

---

### `GET /items`

Returns all items in insertion order.

**Request**
```
GET /items HTTP/1.1
```

**Response — 200 OK**
```json
[
  {"id": 1, "name": "item-001", "created_at": "2026-01-01T00:00:00Z"},
  {"id": 2, "name": "item-002", "created_at": "2026-01-01T00:00:00Z"}
]
```

Empty table returns `[]` (not null, not 404).

---

### `GET /items/:id`

**Request**
```
GET /items/1 HTTP/1.1
```

**Response — 200 OK**
```json
{"id": 1, "name": "item-001", "created_at": "2026-01-01T00:00:00Z"}
```

**Response — 404 Not Found**
```json
{"error": "not found"}
```

---

### `POST /items`

**Request**
```
POST /items HTTP/1.1
Content-Type: application/json

{"name": "new-item"}
```

**Response — 201 Created**
```json
{"id": 1001, "name": "new-item", "created_at": "2026-05-07T12:00:00Z"}
```

`created_at` is the server UTC timestamp at insert time, formatted as ISO-8601.

**Response — 400 Bad Request** (missing or blank `name`)
```json
{"error": "name is required"}
```

---

### `PUT /items/:id`

**Request**
```
PUT /items/1 HTTP/1.1
Content-Type: application/json

{"name": "updated-name"}
```

**Response — 200 OK**
```json
{"id": 1, "name": "updated-name", "created_at": "2026-01-01T00:00:00Z"}
```

The `created_at` field is **not** modified by a PUT; it retains its original value.

**Response — 400 Bad Request** (missing or blank `name`)
```json
{"error": "name is required"}
```

**Response — 404 Not Found**
```json
{"error": "not found"}
```

---

### `DELETE /items/:id`

**Request**
```
DELETE /items/1 HTTP/1.1
```

**Response — 204 No Content** (no body, no Content-Type)

**Response — 404 Not Found**
```json
{"error": "not found"}
```

---

### Runtime configuration summary

| Variable | Default | Description |
|---|---|---|
| `PORT` | `8080` | TCP port to bind |
| `DB_PATH` | `../../data/benchmark.db` | Path to SQLite file |

## Acceptance criteria

These ACs apply to **every** server implementation (0004–0008):

- [ ] AC1: `GET /items` returns 200 and a JSON array
- [ ] AC2: `GET /items` returns `[]` when the table is empty
- [ ] AC3: `GET /items/1` returns 200 and the item object when id exists
- [ ] AC4: `GET /items/9999` returns 404 with body `{"error":"not found"}`
- [ ] AC5: `POST /items` with `{"name":"x"}` returns 201 and the created item (id + name + created_at)
- [ ] AC6: `POST /items` with missing `name` returns 400 with body `{"error":"name is required"}`
- [ ] AC7: `PUT /items/1` with `{"name":"x"}` returns 200 and the updated item (id + name + original created_at)
- [ ] AC8: `PUT /items/9999` returns 404 with body `{"error":"not found"}`
- [ ] AC9: `PUT /items/1` with missing `name` returns 400 with body `{"error":"name is required"}`
- [ ] AC10: `DELETE /items/1` returns 204 with no body
- [ ] AC11: `DELETE /items/9999` returns 404 with body `{"error":"not found"}`
- [ ] AC12: All non-204 responses include `Content-Type: application/json`
- [ ] AC13: Server binds to the port specified by `PORT` env var
- [ ] AC14: Server opens the database at the path specified by `DB_PATH` env var

## Risks

| Risk | Probability | Impact | Mitigation |
|---|---|---|---|
| One server returns `null` instead of `[]` for empty list | Low | Medium | AC2 catches it before the benchmark run |
| `created_at` format differs across servers (timezone offset vs Z) | Medium | Low | Spec explicitly requires ISO-8601 UTC with `Z` suffix; validated in ACs |
| A server pre-loads rows into memory (unfair RAM baseline) | Low | High | RF7 forbids it; manual verification before benchmark run |
