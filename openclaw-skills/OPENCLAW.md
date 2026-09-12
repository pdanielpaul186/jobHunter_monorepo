# OpenClaw × Job Hunter — integration guide

WhatsApp control plane for the app: 3 isolated DMs (one per user) driving
`jobs`, `tracker`, and `prep` skills against the local API + local models.

## Prerequisites

- Full stack running: `docker compose up -d` (backend `:8000`)
- Models available to the Gateway machine:
  - **Local (default):** Ollama with `phi3:mini` (chat) and `llama3.2:3b`
    (resume tailoring via API). Same models the backend uses.
  - **Cloud fallback:** Groq API key if local Ollama is down.
- OpenClaw Gateway installed with the WhatsApp channel plugin.

## Setup

1. Copy the three skills into the Gateway skills dir:
   `openclaw-skills/{jobs,tracker,prep}/SKILL.md`
2. Set Gateway config:
   - `API_BASE=http://localhost:8000/api/v1` (or LAN address if remote)
   - `MODEL_PRIMARY=ollama/phi3:mini`, `MODEL_FALLBACK=groq/llama-3.1-8b-instant` (optional)
3. Pair WhatsApp once per user (QR). The Gateway maps each `senderId`
   to one app user on first login — sessions are never mixed.
4. Each user sends credentials once (`login <email>` flow per your Gateway auth
   setup); the skill stores that sender's JWT + refresh token.

## Auth contract (what the skills rely on)

- `POST /auth/login` → `{access_token (15 min), refresh_token (7 d)}`
- `POST /auth/refresh` → new pair. Interceptor pattern: on 401, refresh once, retry.
- `POST /auth/logout` → clears server cookie.
- First-ever account self-registers as admin; afterwards admin-only.

## Endpoint map (all under `/api/v1`, Bearer JWT)

| Skill action | Method + path |
|---|---|
| Digest / review feed | `GET /jobs?threshold_met=bool&page_size=N` |
| Semantic search | `GET /jobs/search?q=` |
| Job detail + score | `GET /jobs/{id}` |
| Dismiss / undismiss | `POST /jobs/{id}/dismiss`, `DELETE …` |
| Track | `POST /applications {job_id}` |
| Kanban / move | `GET /applications/kanban`, `PATCH /applications/{id} {status[, duplicate_warning]}` |
| Resume generate | `POST /resume/generate {job_id, template_name}` → PDF + DOCX |
| Upload status | `GET /resume/upload-status/{task_id}` (+ SSE `/resume/upload-progress/{id}?token=` — browsers only) |
| Interview prep | `GET /interview-prep/{job_id}`, `POST …/regenerate` |
| Skills / confidence | `GET /users/me/skills`, `PUT …` full list; `GET /users/me/skill-confidence` |
| Preferences (title, primary, threshold) | `PUT /users/me/preferences` (partial merge) |
| Rescore | `POST /jobs/rescore` (background) |
| Scrape trigger (admin) | `POST /jobs/scrape/trigger[?source=]` (202, background) |
| Pipeline health (admin) | `GET /jobs/scraper/status`, `/jobs/scraper/runs`, `/jobs/scheduler/status` |

## Model notes

- Keep chat on `phi3:mini` (fast, local, free). Resume tailoring quality comes
  from the API's `llama3.2:3b`, not the chat model — don't "upgrade" chat and
  expect better resumes.
- Slow operations (scrape, extraction, prep-gen) run minutes on CPU: skills
  acknowledge immediately and report back; never block the chat turn.
- If local Ollama is unreachable, skills degrade to API reads + queue writes,
  and say so plainly.
