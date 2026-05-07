---
name: server-nodejs
description: >
  Patterns and anti-patterns for the Node.js/Fastify server defined in spec 0007.
  Use when implementing or reviewing any file in servers/nodejs/.
  Trigger phrases: "nodejs server", "fastify", "better-sqlite3", "/server-nodejs".
applyTo:
  - "servers/nodejs/**"
---

# Server: Node.js 24 LTS + Fastify 5 + better-sqlite3 (spec 0007)

## Run command

```bash
# servers/nodejs/
node index.js
```

Or via npm script:
```json
{ "scripts": { "start": "node index.js" } }
```

## Dependencies

```json
{
  "dependencies": {
    "fastify": "5.8.5",
    "better-sqlite3": "latest"
  }
}
```

`package-lock.json` must be committed.

## `better-sqlite3` is synchronous by design

`better-sqlite3` provides a **synchronous** API. This is intentional — SQLite is
I/O-bound, not compute-bound, and synchronous access removes async overhead.

```js
// Correct: no await, no promises
const rows = db.prepare("SELECT * FROM items ORDER BY id").all();

// WRONG: there is no .all().then() — better-sqlite3 doesn't return promises
const rows = await db.prepare("SELECT * FROM items ORDER BY id").all();
```

Do **not** wrap `better-sqlite3` calls in `async` functions expecting promises.
The synchronous calls are fast enough that Node.js's event loop handles them fine
for this workload.

## Fastify 5 — basic setup

```js
import Fastify from 'fastify';

const fastify = Fastify({ logger: false });  // disable logger for benchmark accuracy

const port = parseInt(process.env.PORT ?? '8080', 10);
const host = '0.0.0.0';

await fastify.listen({ port, host });
```

## Fastify 5 — route registration with JSON schema

Fastify uses JSON schemas for **fast serialization** (via fast-json-stringify).
Always register schemas on routes that return data:

```js
const itemSchema = {
  type: 'object',
  properties: {
    id:         { type: 'integer' },
    name:       { type: 'string' },
    created_at: { type: 'string' },
  },
  required: ['id', 'name', 'created_at'],
};

fastify.get('/items', {
  schema: {
    response: { 200: { type: 'array', items: itemSchema } },
  },
}, async (request, reply) => {
  return db.prepare('SELECT id, name, created_at FROM items ORDER BY id').all();
});
```

Without the schema, Fastify falls back to `JSON.stringify` (slower) and skips
validation and serialization optimizations.

## Status codes

```js
// POST → 201
fastify.post('/items', {
  schema: { response: { 201: itemSchema, 400: errorSchema } },
}, async (request, reply) => {
  const { name } = request.body ?? {};
  if (!name || name.trim() === '') {
    return reply.code(400).send({ error: 'name is required' });
  }
  const item = insertItem(name);
  return reply.code(201).send(item);
});

// DELETE → 204 (no body)
fastify.delete('/items/:id', async (request, reply) => {
  const deleted = deleteItem(parseInt(request.params.id, 10));
  if (!deleted) return reply.code(404).send({ error: 'not found' });
  return reply.code(204).send();  // .send() with no argument — no body
});
```

**`.send()` must always be called**, even for 204. Without `.send()`, the response
hangs until Fastify times out.

## `created_at` — UTC with Z suffix

```js
// Correct
const created_at = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z');
// Explanation: toISOString() → "2026-01-01T00:00:00.000Z"
// The regex removes milliseconds → "2026-01-01T00:00:00Z"

// WRONG — includes milliseconds
new Date().toISOString()  // "2026-01-01T00:00:00.000Z"
```

## Database setup

```js
import Database from 'better-sqlite3';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const dbPath = process.env.DB_PATH
  ?? path.join(__dirname, '../../data/benchmark.db');

const db = new Database(dbPath, { readonly: false });

// Enable WAL mode for better read concurrency under load
db.pragma('journal_mode = WAL');
```

## Single-process constraint (RF6)

```js
// Correct: single process, no cluster
// Do NOT use:
import cluster from 'cluster';   // WRONG
cluster.fork();                  // WRONG
```

## Path parameters

```js
// Fastify uses :param syntax
fastify.get('/items/:id', async (request, reply) => {
  const id = parseInt(request.params.id, 10);
  if (isNaN(id)) return reply.code(404).send({ error: 'not found' });
  // ...
});
```

## Error response shape

Fastify's default error serializer produces `{"statusCode":..., "error":..., "message":...}`.
Always return explicit objects to match the spec:

```js
// Correct: explicit shape matching spec 0002
reply.code(404).send({ error: 'not found' });

// WRONG: Fastify's default error shape
throw new Error('not found');  // produces {"statusCode":500,"error":"Internal Server Error","message":"not found"}
```

## Anti-patterns

| Anti-pattern | Problem | Fix |
|--------------|---------|-----|
| `await db.prepare(...).all()` | `better-sqlite3` is sync, no promise returned | Remove `await` |
| `.send()` missing on 204 | Response hangs | Always call `.send()` |
| `new Date().toISOString()` as-is | Includes milliseconds `.000Z` | Strip with `.replace(/\.\d{3}Z$/, 'Z')` |
| No JSON schema on route | Skips fast-json-stringify optimization | Always add `schema.response` |
| `throw new Error(...)` for 4xx | Produces wrong error shape | Return `reply.code(4xx).send({error: '...'})` |
| `cluster.fork()` | Violates single-process constraint | Delete it |
