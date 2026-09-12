---
name: prep
description: Resume upload status, tailored resumes, interview prep, skill confidence
triggers:
  - "prep"
  - "resume"
  - "interview"
  - "skills"
api_base: http://localhost:8000/api/v1
model: ollama/phi3:mini for chat; resume tailoring uses llama3.2:3b via the API
---

# Prep Skill

Auth: same per-sender JWT pattern as the jobs skill.

## Actions

### Interview prep
"prep <job title>" → find job_id via `GET {api_base}/jobs?keywords=<title>`, then
`GET {api_base}/interview-prep/{job_id}` (generates on first call — slow on CPU,
warn the user). Summarize: matched vs missing skills, top resources, week-1 plan.
`POST {api_base}/interview-prep/{job_id}/regenerate` refreshes after skill edits.

### Resume upload status
"resume status" → user uploads via web UI; poll
`GET {api_base}/resume/upload-status/{task_id}` and relay stage + percent.
Stages: queued → extracting (LLM, minutes on CPU, 5-min timeout with keyword
fallback) → saving → done. Never re-upload for them.

### Tailored resume
"resume for <job title>" → `POST {api_base}/resume/generate`
`{"job_id": id, "template_name": "modern"}` → returns PDF + DOCX links.
Uses the user's current title (from latest resume role, editable in Settings)
and skill tags — never invent titles or skills.

### Skills + confidence
"skills" → `GET {api_base}/users/me/skills` lists tags.
"confidence" → `GET {api_base}/users/me/skill-confidence` — report top bars
(applied/interview/offer counts) and suggest leaning on proven winners.
"add skill X" → read current list, append, `PUT {api_base}/users/me/skills` full list.
"primary X" → `PUT {api_base}/users/me/preferences` `{"primary_skills": [...]}`.

### Re-match
"rescore" / "re-match" → `POST {api_base}/jobs/rescore` (background). Results land
in Discovered/Review; check back in a few minutes.

### Rules
- Resume/profile writes go through the API only — Gateway holds no ground truth.
- Extraction is slow locally (minutes); always set that expectation first.
- Threshold math refresher: 35% floor for Discovery, soft skills excluded,
  shared language auto-passes with location required.
