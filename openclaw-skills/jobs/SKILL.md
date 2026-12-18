---
name: jobs
description: Search and list matched jobs, trigger scrapes, check pipeline health
triggers:
  - "jobs"
  - "today"
  - "scrape"
  - "status"
api_base: http://localhost:8000/api/v1
model: ollama/phi3:mini (local primary; Groq fallback if configured)
---

# Jobs Skill — 3 isolated DMs

Each WhatsApp `senderId` maps to one app user. On first message: `POST {api_base}/auth/login`
with that user's credentials (asked once, stored in Gateway memory per sender, never mixed).
Attach `Authorization: Bearer <jwt>` to every call. On 401: `POST {api_base}/auth/refresh`
with the stored refresh token, retry once.

## Actions

### Today's digest
"jobs" / "today" / "new jobs" → `GET {api_base}/jobs?threshold_met=true&page_size=10`
Reply top hits with score + platform:
```
*3 new jobs* clearing your bar:
• *Backend Engineer* @ Acme (Hyderabad) [linkedin] — 82%
Reply "prep <title>" for interview plan.
```

### Review queue (below threshold)
"review" / "maybe" → `GET {api_base}/jobs?threshold_met=false&page_size=10` (best-first).
Reply with scores so the human can spot false rejects.

### Trigger scrape
"scrape now" / "run job scrape" →
`POST {api_base}/jobs/scrape/trigger` (LinkedIn then Naukri). Optional `?source=linkedin|naukri` for one source only.
Reply "Started in background — digest email follows on completion." Never block waiting.

### Pipeline health
"status" / "health" → `GET {api_base}/jobs/scraper/status` + `GET {api_base}/jobs/scheduler/status`.
Report per-source state (active/frozen + freeze reason), recent run counts, and next
scheduled run (deadline mode: ready-by time + start time; cron mode: hours).

### Dismiss / track from chat
"dismiss <title>" → find job_id via `GET {api_base}/jobs?keywords=<title>`, then
`POST {api_base}/jobs/{id}/dismiss`. Confirm it's hidden everywhere.
"track <title>" → `POST {api_base}/applications` with `{"job_id": id}`.

### Rules
- Scores are IDF-weighted hard-skill coverage; soft skills never count. Say so if asked.
- A shared programming language auto-passes (language_pass) even under the bar — mention why.
- Below 35% never leaves Review. Jobs outside the user's locations never clear the bar.
- Never invent job details — only relay API data. Summarize descriptions with the model when asked.
