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

## Contexto

Why does this spec exist? What problem, incident, or requirement motivated it?
Link to proposals, issues, or prior art where relevant.

## Objetivo

One sentence. What this spec delivers when implemented.

## Não-objetivos

What is explicitly out of scope to prevent scope creep.

- Not doing X
- Not doing Y

## Requisitos funcionais

| ID | Requisito |
|---|---|
| RF1 | … |
| RF2 | … |

## Contratos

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

## Critérios de aceite

Binary checklist. Each item must be verifiable as pass/fail.

- [ ] AC1: …
- [ ] AC2: …

## Riscos

| Risco | Probabilidade | Impacto | Mitigação |
|---|---|---|---|
| … | Baixa/Média/Alta | Baixo/Médio/Alto | … |
