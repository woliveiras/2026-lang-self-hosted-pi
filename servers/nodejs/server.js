import Fastify from 'fastify'
import { DatabaseSync } from 'node:sqlite'
import { fileURLToPath } from 'url'
import path from 'path'
import { writeHeapSnapshot } from 'node:v8'

const __dirname = path.dirname(fileURLToPath(import.meta.url))

const PORT = parseInt(process.env.PORT ?? '8080', 10)
const DB_PATH = process.env.DB_PATH ?? path.join(__dirname, '../../data/benchmark.db')

// Heap profiling (PROFILE_HEAP=1). Off by default so the hot path is untouched.
const HEAP_PROFILE_ENABLED = process.env.PROFILE_HEAP === '1'
const HEAP_PROFILE_DIR = process.env.HEAP_PROFILE_DIR ?? '/tmp'

const db = new DatabaseSync(DB_PATH)

// WAL mode + busy_timeout: reduces SQLITE_BUSY errors under concurrent load.
db.exec('PRAGMA journal_mode=WAL')
db.exec('PRAGMA busy_timeout=5000')

db.exec(`
  CREATE TABLE IF NOT EXISTS items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT    NOT NULL,
    created_at TEXT    NOT NULL
  )
`)

const fastify = Fastify({ logger: false })

// GET /items
fastify.get('/items', async () => {
  return db.prepare('SELECT id, name, created_at FROM items ORDER BY id ASC').all()
})

// GET /items/:id
fastify.get('/items/:id', async (req, reply) => {
  const row = db.prepare('SELECT id, name, created_at FROM items WHERE id = ?').get(Number(req.params.id))
  if (!row) return reply.status(404).send({ error: 'not found' })
  return row
})

// POST /items
fastify.post('/items', async (req, reply) => {
  const name = (req.body?.name ?? '').trim()
  if (!name) return reply.status(400).send({ error: 'name is required' })
  const createdAt = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z')
  const result = db.prepare('INSERT INTO items (name, created_at) VALUES (?, ?)').run(name, createdAt)
  return reply.status(201).send({ id: result.lastInsertRowid, name, created_at: createdAt })
})

// DELETE /items/:id
fastify.delete('/items/:id', async (req, reply) => {
  const result = db.prepare('DELETE FROM items WHERE id = ?').run(Number(req.params.id))
  if (result.changes === 0) return reply.status(404).send({ error: 'not found' })
  return reply.status(204).send()
})

// PUT /items/:id
fastify.put('/items/:id', async (req, reply) => {
  const name = (req.body?.name ?? '').trim()
  if (!name) return reply.status(400).send({ error: 'name is required' })
  const id = Number(req.params.id)
  const result = db.prepare('UPDATE items SET name = ? WHERE id = ?').run(name, id)
  if (result.changes === 0) return reply.status(404).send({ error: 'not found' })
  const row = db.prepare('SELECT id, name, created_at FROM items WHERE id = ?').get(id)
  return row
})

// GET /debug/heap — V8 heap snapshot dump (only when PROFILE_HEAP=1).
if (HEAP_PROFILE_ENABLED) {
  fastify.get('/debug/heap', async (req, reply) => {
    const ts = new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d{3}Z$/, 'Z')
    const filePath = path.join(HEAP_PROFILE_DIR, `nodejs-${process.pid}-${ts}.heapsnapshot`)
    // writeHeapSnapshot dumps a standard V8 .heapsnapshot file usable by Chrome DevTools.
    writeHeapSnapshot(filePath)
    return { path: filePath, language: 'nodejs' }
  })
  console.log(`heap profiling enabled (dir=${HEAP_PROFILE_DIR})`)
}

await fastify.listen({ port: PORT, host: '0.0.0.0' })
console.log(`listening on 0.0.0.0:${PORT}`)
