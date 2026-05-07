# 0006 — Plan: Server Python

## Overview

Implement the full API contract (spec 0002) in Python using FastAPI + granian + stdlib sqlite3.

## Implementation order

1. `requirements.txt` — pinned dependencies
2. `main.py` — FastAPI app with all 4 endpoints, env config

## Notes

- `sqlite3` is stdlib — no extra driver needed
- `check_same_thread=False` needed for FastAPI's async context
- granian run command documented in spec; `make build-python` only creates the venv
