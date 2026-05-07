# 0007 — Plan: Server Node.js

## Overview

Implement the full API contract (spec 0002) in Node.js 24 using Fastify 5 and better-sqlite3.

## Implementation order

1. `package.json` — ESM, engines, pinned deps
2. `server.js` — Fastify app + all 4 endpoints

## Notes

- better-sqlite3 is synchronous — no async/await needed for DB calls
- ESM (`"type": "module"`) required per spec RF6
- `npm ci` produces `package-lock.json` on first run
