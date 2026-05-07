---
number: NNNN
slug: short-description
status: Draft
created: YYYY-MM-DD
updated: YYYY-MM-DD
owner: "@username"
depends_on: []
blocks: []
---

# NNNN — Title

## Context

Why does this spec exist? What problem, incident, or requirement motivated it?
Link to proposals, issues, or prior art where relevant.

## Goal

One sentence. What this spec delivers when implemented.

## Non-goals

What is explicitly out of scope to prevent scope creep.

- Not doing X
- Not doing Y

## Functional requirements

| ID | Requirement |
|---|---|
| RF1 | … |
| RF2 | … |

## Contracts

Concrete, copy-pasteable definitions. SQL DDL, HTTP request/response examples,
data schemas. No prose — show the actual shape.

```
Example endpoint:

POST /items
Content-Type: application/json

{"name": "item-name"}

→ 201 Created
{"id": 1, "name": "item-name", "created_at": "2026-01-01T00:00:00Z"}
```

## Acceptance criteria

Binary checklist. Each item must be verifiable as pass/fail.

- [ ] AC1: …
- [ ] AC2: …

## Risks

| Risk | Probability | Impact | Mitigation |
|---|---|---|---|
| … | Low/Medium/High | Low/Medium/High | … |
