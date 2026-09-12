---
name: tracker
description: Move applications across the board, resolve repost warnings
triggers:
  - "applied"
  - "interview"
  - "offer"
  - "reject"
  - "board"
  - "warning"
api_base: http://localhost:8000/api/v1
model: ollama/phi3:mini (local primary; Groq fallback if configured)
---

# Tracker Skill

Auth: same per-sender JWT pattern as the jobs skill.

Valid transitions: discovered→applied→interview→offered|rejected, any→archived.
Never propose an invalid jump — the API rejects it.

## Actions

### Board summary
"board" / "status" → `GET {api_base}/applications/kanban`.
Reply counts per column plus ⚠ warnings:
```
Discovered 5 (2 top) • Applied 2 • Interview 1 • Offered 0 • Rejected 1
⚠ 1 repost warning needs your call.
```

### Move a card
"moved X to interview" / "mark X applied" / "archive X":
1. `GET {api_base}/applications` → fuzzy-match title.
2. `PATCH {api_base}/applications/{id}` with `{"status": "<state>"}`.
3. Confirm, or relay the 400 reason for illegal jumps.

### Repost warnings (⚠ duplicate_warning)
When a posting resurfaces for an already-applied job, the card carries
`duplicate_warning: true`. Present both options, never decide alone:
- "apply again" → `PATCH {id}` `{"status": "<same>", "duplicate_warning": false}`
- "hide" → `POST {api_base}/jobs/{job_id}/dismiss` (vanishes everywhere)

### Rules
- Dismissing a tracked job via API is refused when actively tracked — tell the
  user to archive/move it on the board instead.
- Feeds never show tracked jobs; if the user "can't find" one, check the board first.
