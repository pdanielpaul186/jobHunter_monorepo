# Job Hunter — System Architecture

> Local-first, open-source, multi-agent job search tracker for 3–6 users.  
> Scrapes LinkedIn (guest API) + Naukri (Camoufox stealth), scores every job against your skill tags, surfaces what clears your bar, and tracks the whole pipeline — Kanban, tailored resumes, interview prep, digests.

---

## 1. High-Level Overview

```
Angular (Vercel :8080) ──REST /api/v1──▶ FastAPI (Render/Docker :8000)
                                          ├─ REST routers (auth, jobs, applications, resume, interview, users, health)
                                          ├─ LangGraph pipeline (fetch → extract → score → threshold → notify)
                                          ├─ Scraper pools (Playwright Chromium + Camoufox Firefox)
                                          ├─ Model layer (Ollama primary │ Groq fallback)
                                          ├─ Scheduler (deadline-aware APScheduler)
                                          └─ Postgres + pgvector (Supabase / Docker)
                                   
OpenClaw Gateway (M1 :18789, optional) ──REST──▶ FastAPI
     ↑ WhatsApp (3 isolated DMs)
SendGrid/Mailjet SMTP ──digests──▶ users
```

| Tier | Local (`docker compose up -d`) | Cloud (Render Starter 2 GB) |
|---|---|---|
| DB | Docker `pgvector/pg16` | Supabase Postgres + pgvector |
| LLM | Ollama on `:11434` | **Groq** (`llama-3.1-8b-instant`, `llama-3.3-70b` fallback) — same `ModelClient` interface, switched by `LLM_BACKEND=groq` |
| Embeddings | `nomic-embed-text` (Ollama) | **HF Inference** (`BAAI/bge-small-en-v1.5` via `api-inference.huggingface.co` → fallback `router.huggingface.co`, token `HF_API_TOKEN`) → if both DNS-fail, auto-switches to **local ONNX** `fastembed` (`bge-small-en-v1.5`, no Torch) |
| Scrapers | Both (LinkedIn guest + Naukri Camoufox) | Both (Docker image bundles both browsers via `camoufox fetch`) |
| Scheduler | APScheduler in-process | Same + GitHub Actions cron hitting `POST /jobs/scrape/trigger` with `X-Cron-Secret` |
| Frontend | `ng serve :4200` proxied to `:8000` | Vercel Hobby, `/api/*` rewritten to Render |

Key invariant: **all jobs, scores, dismissed, Kanban rows, prep, and scraper logs are per-user** — `current_user` gates every query.

---

## 2. Repository Layout

```
.
├── backend/
│   ├── app/
│   │   ├── main.py                    # FastAPI app, lifespan, CORS, global handler
│   │   ├── config.py                  # Pydantic Settings (JWT, DB, Ollama/Groq/HF, scraper, scheduler, SMTP)
│   │   ├── constants.py               # Single source for magic numbers (thresholds, caps, timeouts, token limits)
│   │   ├── database/
│   │   │   ├── models.py              # SQLAlchemy models + Base
│   │   │   └── session.py             # AsyncEngine (+asyncpg), SyncEngine, AsyncSessionLocal, init_db
│   │   ├── api/
│   │   │   ├── deps.py                # get_current_user, get_current_admin_user, get_optional_admin_user, assert_not_dismissed, JWT helpers
│   │   │   └── v1/
│   │   │       ├── auth.py            # /auth/* (register with invite-mode, login, refresh, me, invite CRUD)
│   │   │       ├── users.py           # /users/me/* (profile, preferences partial-merge, skills tags, skill-confidence, dashboard-stats, scraper-status)
│   │   │       ├── jobs.py            # /jobs/* (list/search/detail, dismiss, rescore, scrape trigger with force + cooldown, scraper runs/status, scheduler status)
│   │   │       ├── applications.py    # /applications/* (list, create, get, patch state machine, kanban, tailored-resume generation)
│   │   │       ├── resume.py          # /resume/* (upload → async SSE, upload-status, template listing/generation)
│   │   │       ├── interview.py       # /interview-prep/{job_id} (gap analysis → resources → plan)
│   │   │       └── health.py          # /health, /ready (DB + Groq/Ollama reachability)
│   │   ├── agents/
│   │   │   ├── base.py                # BaseAgent + CircuitBreaker (freeze on overload)
│   │   │   ├── graph.py               # LangGraph (pipeline: fetch→extract→embed→score→threshold→notify)
│   │   │   ├── fetcher/
│   │   │   │   ├── base_fetcher.py    # _safe_goto, _assert_not_blocked, humanization helpers
│   │   │   │   ├── linkedin_guest.py  # Guest JSON/HTML, detail fetch, stealth pool
│   │   │   │   └── naukri.py          # Camoufox HTML, card parsing, skill-tag reuse
│   │   │   ├── scoring/
│   │   │   │   ├── skill_extractor.py # Fast keyword tagger (word-boundary, aliases, ambiguous-skill rules)
│   │   │   │   ├── matcher.py         # IDF-weighted tag overlap matcher
│   │   │   │   └── threshold.py       # Per-user bar with role adjustments
│   │   │   ├── resume_builder/        # Jinja2 + WeasyPrint/pdfkit, template registry
│   │   │   └── interview_prep/        # analyzer.py, material_finder.py, planner.py
│   │   ├── services/
│   │   │   ├── model_client.py        # Unified LLM + embeddings client (Ollama ↔ Groq/HF, overload retry)
│   │   │   ├── scraper_pool.py        # Playwright Chromium pool (rate limits, humanization)
│   │   │   ├── camoufox_pool.py       # Patched Firefox pool (Akamai bypass)
│   │   │   ├── scheduler.py           # Deadline-aware scheduler + run_daily_scrape
│   │   │   └── notification.py        # SMTP digest (stdlib smtplib, Mailjet-friendly throttling)
│   │   ├── schemas/__init__.py        # Pydantic request/response schemas for all resources
│   │   └── utils/
│   │       ├── retry.py               # with_overload_retry (429/502 + pgbouncer prepared-stmt)
│   │       ├── dedupe.py              # job_fingerprint + jd_duplicate (Jaccard)
│   │       └── skills.py              # normalize_skills, canonical_skill, match_skills, location_ok
│   │   └── ...
│   ├── requirements.txt
│   └── Dockerfile / Dockerfile.cloud  # Local (all browsers) vs cloud (lean, groq, no Ollama daemon)
├── frontend/
│   ├── src/
│   │   ├── app/
│   │   │   ├── core/                  # AuthService, auth.interceptor, constants (APP threshold, page sizes)
│   │   │   ├── shared/                # Shared components/pipes (loader, error)
│   │   │   ├── features/
│   │   │   │   ├── dashboard/         # Top jobs to review, stats, trigger actions
│   │   │   │   ├── job-detail/        # Job view + score breakdown
│   │   │   │   ├── applications/      # Kanban board
│   │   │   │   ├── resume-builder/    # Upload → skill review → tailor
│   │   │   │   ├── interview-prep/    # Gap resources + plan
│   │   │   │   ├── processes/         # Scraper health, run logs
│   │   │   │   ├── extraction/        # SSE % + stage log (resume pipeline)
│   │   │   │   └── settings/          # General + Danger zone (delete modes)
│   │   │   ├── app.component.ts       # Top nav, toasts, auth gating
│   │   │   └── app.routes.ts
│   │   └── styles.scss                # Global theme (Material + custom jh-* utilities, skeletons)
│   ├── vercel.json                    # SPA fallback + /api/* → Render proxy
│   └── nginx.conf / proxy.conf.json
├── openclaw-skills/                   # jobs/, tracker/, prep/ — SKILL.md specs + OPENCLAW.md guide
├── docker-compose.yml                 # postgres:16+pgvector, redis, ollama (local)
├── init-pgvector.sql
└── docs/
    ├── ARCHITECTURE.md                # (this file)
    └── deploy.md                      # Cloud deploy cookbook
```

---

## 3. Data Model (Postgres + pgvector)

All UUID PKs, UTC timestamps, JSONB for semi-structured lists.

### Core entities

- **users** — `id, email (unique), name, password_hash, resume_text, skills jsonb (string[] tags), preferences jsonb (locations, roles, threshold, current_title, etc.), whatsapp_id, is_active, is_admin, last_scrape_trigger_at, created_at, updated_at`
- **jobs** — `id, source (linkedin|naukri), source_job_id, job_url, title, company, location, description, requirements, salary_min/max, job_type, posted_at, fetched_at, skills_required jsonb (string[] tags), dedup_key varchar(300) (title+company fingerprint), embedding vector(768) (nomic-embed-text)`
  - Unique on `(source, source_job_id)`; `ivfflat` index on `embedding`; indexes on `(source, fetched_at)` and `(location, posted_at)`
- **job_scores** — per-user, per-job: `id, user_id→users, job_id→jobs, score float 0–100, matched_skills jsonb, missing_skills jsonb, languages_matched jsonb, language_pass bool, threshold_met bool, scored_at`
  - Unique `(user_id, job_id)`; index `(user_id, threshold_met)`
- **applications** — Kanban state machine: `id, user_id→users, job_id→jobs, status enum (discovered→applied→interview→offered/rejected/archived), applied_at, interview_scheduled_at, offer_received_at, rejected_at, notes, resume_version_id→resume_versions, cover_letter, auto_discovered bool, duplicate_warning bool, created_at, updated_at`
  - Unique `(user_id, job_id)`; index `(user_id, status)`
  - `auto_discovered` = system-created Discovered rows (prunable on rescore); `duplicate_warning` = repost surfacing flag
- **dismissed_jobs** — per-user hide list: `id, user_id→users, job_id→jobs, created_at`; unique `(user_id, job_id)` — hides from *all* feeds + kanban + detail (404) for that user; board-owned for untracked only (tracked → refused, must archive)
- **resume_versions** — tailored outputs: `id, user_id→users, content jsonb, template_name, pdf_url, docx_url, generated_for_job_id→jobs, created_at`
- **interview_prep** — per-user, per-job: `id, user_id→users, job_id→jobs, matched_skills, gap_skills, learning_resources jsonb, study_plan jsonb, created_at, updated_at`; unique `(user_id, job_id)`
- **scraper_runs** — observability + freeze: `id, source, status enum (running|success|partial|failed|frozen), jobs_found, jobs_new, error, frozen_until, started_at, completed_at`; indexes `(source)`, `(source, started_at)`
- **invite_codes** — `id, code unique, created_by→users, max_uses, uses, expires_at, created_at`
- **_sqlalchemy bookkeeping** — `scraperstatus` enum (running|RUNNING|success|…); `invite_codes` FK to users

### Vector detail
- Extension `vector` (`pgvector`) enabled at first boot (`CREATE EXTENSION IF NOT EXISTS vector` before `create_all`).
- `jobs.embedding` is `Vector(768)` — only populated when embeddings are enabled and enrichment succeeds; search (`/jobs/search`) gracefully degrades to tag search when not.

---

## 4. LLM & Embeddings — Detailed

### 4.1 Strategy — dual backend, single interface

All LLM access flows through **`services/model_client.py` → `ModelClient`** so scoring, extraction, resume, and prep code never branches on provider.

| Concern | Local (`LLM_BACKEND=ollama`) | Cloud (`LLM_BACKEND=groq`) |
|---|---|---|
| Chat | `ChatOllama` (`OllamaEmbeddings` + `ChatOllama`) against `http://ollama:11434` | `ChatGroq` (`GROQ_API_KEY`, `GROQ_MODEL=llama-3.1-8b-instant`, fallback `llama-3.3-70b`) |
| Embeddings | `nomic-embed-text` (Ollama, 768 dims) | **HF Inference** primary (`BAAI/bge-small-en-v1.5` on `api-inference.huggingface.co` → fallback `router.huggingface.co`) using `HF_API_TOKEN`; on DNS failure auto-swaps to **local CPU** `sentence-transformers` `bge-small-en-v1.5` (no network). Toggle `EMBEDDINGS_ENABLED=False` disables entirely |
| Behavior | Free, offline, slower | Fast, free-tier, rate-limited |

Selection is **one line**: `_is_groq() = bool(GROQ_API_KEY)` (or `LLM_BACKEND==groq`). `ChatGroq` and `ChatOllama` share the LangChain chat interface; `_make_chat` picks per-model (extract/resume/prep) with tuned `temperature` + `num_predict` caps.

Settings in `config.py`: `LLM_BACKEND, OLLAMA_BASE_URL, OLLAMA_*_MODEL, OLLAMA_TIMEOUT/NUM_CTX, GROQ_API_KEY/MODEL/FALLBACK, HF_API_TOKEN/MODEL, EMBEDDINGS_ENABLED`. Defaults are local-only; cloud injects Groq/HF via Render env.

### 4.2 Where each model is used

- **Skill extraction** (`_HF? No — chat`): resume + job requirement tagging via chat completion (see §6). Primary responsibilities: `skill_extractor`.
- **Job matching** (`matcher.py`): tag overlap scorer (IDF-weighted, see §6) + optional language-pass gate. *(Embeddings are not used for threshold; stored vectors support semantic search without influencing the board.)*
- **Resume building** (tailoring): `resume_builder` chat reorders/explains extracted skills into the chosen template; not auto-written from scratch.
- **Interview prep** (`interview_prep`): analyzer → material_finder → planner chain; chat generates resource lists and weekly plans grounded in gap skills.

### 4.3 Embeddings lifecycle

1. On job ingest, if `EMBEDDINGS_ENABLED` and embeddings available: `get_embedding(text)` (job title+description) → `jobs.embedding`. Local Ollama uses `aembed_query`; cloud uses `_HFEmbeddings.aembed_query` (POST `{inputs: text}` with Bearer token, 30s timeout, two URLs, DNS-aware retry). On DNS `No address` the client **disables embeddings fast** (no 10m `overload_retry`) and flips to local `SentenceTransformer` on next call.
2. Stored vectors back semantic search (`GET /jobs/search?q=`): `GET /jobs/search` cosine-orders on `jobs.embedding`. Without embeddings the endpoint degrades to filtered/tag search — the Kanban threshold never blocks on embeddings.
3. Dimensions are locked at `EMBEDDING_DIM=768` (`constants.py`).

### 4.4 Caps, timeouts, and resilience

- **Output caps** (`constants.py`): `MAX_OUTPUT_TOKENS_EXTRACT=1000, RESUME=700, PREP=1500` bound worst-case CPU inference (2 tok/s class). `with_overload_retry` (502/429 + `temporarily overloaded` + `pgbouncer prepared-statement`) waits `OVERLOAD_WAIT_SECONDS=600` × `MAX_RETRIES=3` for transient overload; DNS disables embeddings fast instead of retrying overload.
- **Resume LLM timeout**: `RESUME_LLM_TIMEOUT_SECONDS=300` single-call (see §8) — on expiry the pipeline falls back to keyword + heuristic title.
- **Observability**: model calls are structured-logged; chat model + token counts surface via `api/v1/health` (`ollama` field reports Groq or Ollama reachability per `LLM_BACKEND`).

### 4.5 What Are Embeddings? — Plain English + How *This* Project Uses Them

**The idea in one line:** an embedding turns *meaning* into *math* — a piece of text (a job title + description, or your query `“backend with Python and AWS”`) is mapped to a point in 768-dimensional space (`Vector(768)`). Close points = close meaning, even when the words differ (`“container orchestration” ↔ “Kubernetes”`, `“JS” ↔ “JavaScript”`).

**Analogy:** think of every job as a star in a 768-axis galaxy. `nomic-embed-text` (local) and `BAAI/bge-small-en-v1.5` (HF, cloud) are the telescopes that place the star. Two stars near each other share intent — not spelling.

**Why not just tags?** Tag overlap (`match_skills`) decides the **board** (`threshold_met`, location-gated, IDF-weighted in `matcher.py`) — it’s strict and auditable. Embeddings power the **other** discovery path: **semantic search** (`GET /jobs/search?q=`), where a free-form sentence finds jobs by *idea* even with zero shared keywords. Score = `1 − cosine_distance(embedding)` via `pgvector`’s `ivfflat` index (`embedding vector_cosine_ops`), stored in `jobs.embedding` as `Vector(768)` (see §3).

**In this codebase:**
- **Where vectors come from:** `services/model_client.py`. Local: `OllamaEmbeddings(nomic-embed-text)` → `aembed_query`; Cloud: `_HFEmbeddings` POSTs `{inputs: text}` to `api-inference.huggingface.co/models/BAAI/bge-small-en-v1.5` (Bearer `HF_API_TOKEN`, fallback `router.huggingface.co`). On `No address`/DNS failure the client flips to a local ONNX fallback or fast-disables — Kanban never blocks on embeddings.
- **What we embed, when:** at ingest, after `skills_required` is tagged, `get_embedding(title + " " + description[:~4k])` → `jobs.embedding`. Batched via `get_embeddings` when needed. Null embedding is allowed; `GET /jobs/search` then degrades to filtered/tag search.
- **How we store & index:** `jobs.embedding Vector(768)` + `ivfflat … vector_cosine_ops` + `pg_extension vector` (created before `create_all` so pgbouncer DDL doesn’t poison the transaction). `health.py` checks `SELECT 1` and LLM reachability, not embedding health — embedding failure is intentionally non-fatal.
- **Cost & control:** embeddings are the *non-critical* path — threshold, location, and soft-skill exclusion never depend on them. That’s why the board stays fast offline (Ollama) and still works in cloud when HF hiccups. Dimension, token caps, and timeouts remain tunable in `constants.py` (`EMBEDDING_DIM, JD_SNIPPET_CHARS, EMBEDDINGS_ENABLED`).

**Showcase takeaway:** tag scoring = *precision* (you know why a job landed on your board); embeddings = *recall* (you find what you didn’t know how to name). One decides, the other discovers.

---

## 5. API Surface (`/api/v1`, JWT Bearer; `X-Cron-Secret` for cron)

| Prefix | Notable endpoints | Auth | Notes |
|---|---|---|---|
| `POST /auth/register` | `{email, password, name, invite_code?}` → `UserProfile` | `invite`-mode gate (first user → auto-admin, then invite or admin) | Invite consumed atomically |
| `POST /auth/login`, `/auth/refresh`, `POST /auth/logout`, `GET /auth/me` | tokens | Public / refresh / bearer | |
| `POST /auth/invite`, `GET /auth/invites` | invite CRUD | Admin | |
| `GET /users/me`, `PUT /users/me`, `PUT /users/me/preferences` (partial merge), `PUT /users/me/skills` (replace tags), `GET /users/me/scrape-plan` (next keyword/location slice), `GET /users/me/skill-confidence`, `GET /users/me/dashboard-stats`, `GET /users/admin/*` | profile & preferences | Bearer (admin where noted) | Preferences merge preserves unspecified keys; scrape-plan mirrors scheduler `_queries_for_user` |
| `GET /jobs` (filters: source, location, company, salary, keywords, `threshold_met`, pagination), `GET /jobs/search?q=`, `GET /jobs/{id}`, `POST /jobs/{id}/dismiss`, `DELETE /jobs/{id}/dismiss`, `POST /jobs/rescore`, `POST /jobs/scrape/trigger[?source=&force=]`, `GET /jobs/scraper/runs`, `GET /jobs/scraper/status`, `GET /jobs/scheduler/status` | jobs & scraping | Bearer; scrape is admin + 10m cooldown (`SCRAPE_TRIGGER_COOLDOWN_MINUTES`), `force=true` bypasses, cron bypasses via `X-Cron-Secret` | Feed excludes `dismissed` + already-tracked jobs; `dismiss` refuses tracked non-archived (must archive), clears stale Discovered |
| `GET /applications`, `GET /applications/kanban`, `POST /applications` (track), `GET /applications/{id}`, `PATCH /applications/{id}` (state machine `discovered→applied→interview→offered\|rejected→archived`), `POST /applications/{id}/resume` (tailor), `DELETE /applications/{id}` | board | Bearer; `duplicate_warning` is PATCH-clearable; Kanban enriches each app with its `JobScore` |
| `POST /resume/upload` (202 + `task_id`), `GET /resume/upload-status/{id}` (owner-only), `GET /resume/upload-progress/{id}?token=` (SSE, owner-only), `GET /resume/text?full=`, `GET /resume/preview?refresh=`, `GET /resume/preview/ats-report`, `POST /resume/generate` (requires uploaded body), `GET /resume/versions`, `GET /resume/versions/{id}`, `GET /resume/templates` | resume | Bearer; `users.resume_text` = canonical text (optional managed skills footer); SSE uses access-token query because `EventSource` can't send headers |
| `GET /interview-prep/{job_id}`, `POST /interview-prep/{job_id}/regenerate`, `GET /interview-prep/{job_id}/resources|plan` | prep | Bearer; regenerates when skills change |
| `GET /health`, `GET /ready` | probes | Public | Health checks DB `SELECT 1` + LLM backend reachability |

CORS is restricted to `CORS_ORIGINS` (Vercel + localhost). SMTP is decoupled (see §9).

---

## 6. Scoring Engine — From JD to `threshold_met`

```
Job ingest (scraper)
  → fast_job_skills(title + description)  — keyword tagger over SKILL_KEYWORDS (≈30–60 terms) + aliases
  → stored as Job.skills_required[] (Jaccard-tagged later)

Resume upload parse (PDF/DOCX)
  → heuristic_title + keyword → LLMcapped single-call skill extraction (see §8)

Matching (per user, per job)
  normalize_skills (case/whitespace) → canonical_skill (lower, strip parens, alias map)
  match_skills(user_tags, job_tags) → { score 0–100, matched[], missing[], language_pass, languages_matched }
    • Tag overlap with word-boundary + whole-token containment
    • SOFT_SKILLS never enter the percentage (see constants.py)
    • LANGUAGES: shared language → auto-pass
    • Score is IDF-weighted (rare skills count more) or plain coverage

Threshold gate (applied twice: graph node + rescore helper)
  threshold_met = (score ≥ MIN_DISCOVERY_SCORE (35) AND (score ≥ user_threshold OR language_pass)) AND location_ok(job.location, preferred_locations)
  • location_ok: substring match in preferences.locations (e.g., “Bangalore” matches “Bengaluru (Hybrid)”); remote respects opt-in
  • Reverse-location gate: if user pins a location, other zones are filtered at insert *and* score time

Board routing
  threshold_met → get_or_create_discovered (auto_discovered=True)
  Below 35% → never Discovered (stays in Review)
  Rescore prunes stale auto_discovered rows whose threshold_met evaporates; manual tracks stay
```

Tuning lives in `constants.py`: `DEFAULT_SCORE_THRESHOLD=70, MIN_DISCOVERY_SCORE=35, SOFT_SKILLS, LANGUAGES, MIN_SKILLS_SUGGESTION_COUNT`, scoring weights in `matcher.py`.

---

## 7. Deduplication & Repost Warnings

- **Key**: `dedup_key = job_fingerprint(title, company)` — normalized lower, alias-squashed, seniority-insensitive, noise-stripped. Coarse candidate only.
- **JD similarity**: `jd_duplicate(a, b)` = Jaccard on description token sets (≥0.8 = duplicate). Different teams hiring the same role with different JDs → kept separate.
- **Lifecycle**:
  - At insert: `(dedup_key, Job.dedup_key + description set)` dedup check → duplicates are **skipped** (not inserted) and increment `content_dupes_skipped`.
  - At repost time: `_flag_reposts` scans `APPLIED|INTERVIEW|OFFERED` applications whose `(dedup_key, JD)` matches the incoming duplicate → `duplicate_warning=True` on that Kanban card. UI shows ⚠ + *Apply again* / *Hide*.
  - One-shot fixer `dedupe_once.py` (explicit delete of child `job_scores, applications, interview_prep, dismissed_jobs` then `jobs`) previously collapsed 10 reposts (92→82).

Unique guard: `UNIQUE(source, source_job_id)`; bulk insert uses `pg_insert(...).on_conflict_do_nothing(index_elements=[source, source_job_id])` so source-scoped IDs never overwrite cross-source rows.

---

## 8. Resume Pipeline

```
Upload (multipart)
  → fast parse: PyMuPDF → pdfplumber fallback ("Is it scanned? Try DOCX" on empty)
  → 202 + task_id, background task immediately

Background (asyncio.wait_for 300s, single LLM call)
  extract_resume_all(prompt = skills[] + current_title + experience most-recent-first, capped to RESUME_TEXT_CHARS=8000)
  On timeout/error → fallback_resume_result: _fallback_extract (keyword) + heuristic_title (first role line under “Experience”)
  Merge: merge_skills(existing_user_tags, extracted_tags) (canonical dedupe, keep first casing)
  Success → user.resume_text, user.skills, preferences.current_title|experience updated

Progress (two consumers)
  Poll: GET /resume/upload-status/{task_id} → {status, progress, progress_pct (5→30→70→85→100), used_fallback}
  Stream: GET /resume/upload-progress/{task_id}?token= → SSE every 1s → {pct, stage, status, error, elapsed, fallback}
```

---

## 9. Application State Machine & Board UX

States: `discovered (default) → applied → interview → offered|rejected → archived`. Any → `archived`.

- `GET /applications/kanban` enriches every application with its `JobScore` (score + matched/missing) and splits the `discovered` column into *Top matches (≥70)* and *Also worth a look (<70, score-sorted)* for the 2-state discovery ask.
- **Drag-and-drop** (applications board): DnD across columns with allowed-edge highlighting; `PATCH` enforces the state machine server-side — illegal drops are rejected with an error toast.
- **Dismiss**: `POST /jobs/{id}/dismiss` hides from *all* feeds + kanban + detail (404 even with direct ID) — per-user, per-job. Refused for non-(discovered|archived) tracked rows (“move or archive instead”). Clearing also deletes the stale auto-discovered application row. Undo: `DELETE /jobs/{id}/dismiss`. No global “hidden list” UI — say the word if wanted.
- **Skill bars** on the resume page come from `GET /users/me/skill-confidence` — points per `matched_skills` in applied/interview/offered history, peak-normalized to 100 for “confidence guiding the next apply.”

---

## 10. Scraping & Anti-Blocking

### Providers
- **LinkedIn**: headless guest `jobs-guest/jobs/api/seeMoreJobPostings/search` (no cookie/auth, paginated HTML) with Playwright + `playwright-stealth`. Detail pages fetched per-job (capped `LINKEDIN_DETAIL_CAP=30` per run) for full descriptions; rotation covers the rest. Period: `f_TPR=r259200` (3 days) + Swahili-ish slop — all tuned in `constants.py`.
- **Naukri**: no stable JSON API exposed to guest — **Camoufox** (patched Firefox, `AsyncCamoufox(headless, os=windows, humanize)`) over the HTML search `.../software-engineer-jobs-in-bangalore` paginator, warm idle + rate waits. Carries the `.camoufox` cache pre-baked in the Docker image for read-only runtimes.

### Stealth + rate discipline
- `playwright-stealth` (Chromium) + randomized `user_agent/viewport/timezone` + persisted `cookie` jar per source.
- Humanization: Weibull-distributed 2–8s delays, scroll/mouse, fresh `BrowserContext` per request, per-source cookie persistence.
- Rate caps: `SCRAPE_RATE_LIMIT_LINKEDIN=60, NAUKRI=20` per hour (sliding window), enforced in `scraper_pool.get_context` / `camoufox_pool.get_page` (blocks until the oldest slot slides off, with progress logging). Public guest limits are tighter than authenticated.

### Freeze logic (user-invisible recovery)
- Per-source `CircuitBreaker` (failure_threshold 5, recovery_timeout 3600s, half_open 3).
- On `BlockedError` / HTTP 403/429/timeout / “blocked”: `record_failure` → freeze row (`frozen_until = now + SCRAPE_FREEZE_HOURS`), scheduler skips until thaw, visible only as greyed status + countdown. No manual cooldown for the user.

---

## 11. Search Queries & Location

`_scrape_queries(source)` builds **primary_skills-first** (starred in Resume page) rotation; secondary skills are “nice-to-have” and no longer scraped (previous LinkedIn+Naukri rotation wasted the hourly budget on weak matches). Falls back to `roles/keywords/current_title`, then four hard defaults. Yandex-ish trick: each run picks the next slice `width=FETCH_KEYWORDS_LIMIT` offset by total `ScraperRun` count, so successive runs cover the full vocabulary.

Location filtering is **post-fetch**, against the union of all active users’ `preferences.locations`. A job whose `location` matches none of the requested zones is dropped before insert (`location_filtered` counter logged) — the only zone-relevant jobs survive.

---

## 12. Scheduler & Notifications

- **APScheduler (AsyncIOScheduler)** with timezone `SCHEDULER_TIMEZONE`.
- Dual mode: `SCRAPE_DEADLINE="08:00,20:00"` → deadline-aware (one-shot `DateTrigger` per deadline, start = `next_deadline − Σ(mean_duration) − max(600, 0.25·Σ)`, late → “starts ASAP” with flag). Unset → legacy `CronTrigger(hour=6,18)`.
- Historical mean comes from `C.SCHEDULE_HISTORY_RUNS=5` successful runs (`estimate_durations`). Durations are observed end-to-end (including detail pages).
- Hard per-source ceiling `SCRAPE_RUN_TIMEOUT_SECONDS=2700` prevents browser hangs; browser `new_page()` has a 30s rebuild-on-die guard (context closed → fresh `new_context` + `stealth_async` → retry once).
- On finish: pipelines score, then `_send_digests(run_started_at)` emails each user their newly-above-threshold jobs: `Job, JobScore` where `scored_at ≥ run_started_at`, capped to `EMAIL_DIGEST_LIMIT=20`, rate-paced by `EMAIL_SEND_GAP_SECONDS=2`, retrying SMTP 4xx (Mailjet 429) with escalating 60s waits (`EMAIL_MAX_RETRIES=3`).
- Manual trigger: `POST /jobs/scrape/trigger[?source=linkedin|naukri&force=bool]` is admin-only with 10m cooldown (`SCRAPE_TRIGGER_COOLDOWN_MINUTES`). Cooldown is **success-only** (set on `new_jobs>0`, cleared on empty fetch so the next trigger is immediate); `force=true` bypasses with a confirmation dialog. GitHub Actions cron hits the same endpoint via `X-Cron-Secret` without auth.

Email backend here is **plain `smtplib` + `MIMEMultipart`** (stdlib, HPKE Mailjet-friendly throttling, no SendGrid bill). All secrets live in Render env.

---

## 13. Scrapers & Schedules — Render Note

`render.yaml` is `starter`-plan, port `${PORT:-8000}`. The cloud `Dockerfile.cloud` (single-stage `playwright/python:noble`) bundles both browsers: `playwright install chromium` + `camoufox fetch` baked around the `appuser` home so read-only runtimes don’t try to create `~/.camoufox` at start. Non-blocking warmup (`asyncio.create_task(_warm_browsers())` in `app.main.lifespan`) keeps the Render port scan under ~5s; first scrape lazily initializes if warmup hasn’t finished.

Naukri’s age filter is also primary-only: card header `span.job-post-day` → `_parse_posted_age` keeps ≤3 days (“Just now”/“Today”/“N days”), dropping stale reposts before budgeting.

---

## 14. Security, Config, and Conventions

- **Auth**: HS256, 15m access / 7d refresh, `HTTPBearer` + `WWW-Authenticate`; HttpOnly `refresh_token` cookie on login/refresh; global `Exception` handler; exception-handler collapse. Registration mode `open|invite|closed` (default `invite`) with invite_codes table and per-code `max_uses/expires_at` — first-ever user auto-admin.
- **Env**: `Settings(BaseSettings, env_file=.env, extra=ignore)` — `JWT_SECRET, DATABASE_URL, REDIS_URL, LLM_BACKEND, GROQ_API_KEY, HF_API_TOKEN, HF_EMBED_MODEL, EMBEDDINGS_ENABLED, REGISTRATION_MODE, CRON_SECRET, SCRAPE_*_ENABLED, CORS_ORIGINS, SMTP_*, OPENCLAW_*`. See `.env.example`.
- **Tunable surface**: everything user-visible lives in `constants.py` so product changes never touch logic — scrape distances, caps, token limits, debounce timings, skill-taxonomy seeds.
- **Migrations**: `init_db()` `CREATE EXTENSION vector` before `Base.metadata.create_all` (outside the DDL transaction so pooler `CREATE EXTENSION` failures don’t poison it), then idempotent `ADD COLUMN IF NOT EXISTS` for later columns (`dedup_key, languages_matched, language_pass, auto_discovered, duplicate_warning, last_scrape_trigger_at`). Enum value `running/RUNNING` is added tolerate-already-exists.
- **Docker**: `compose.yml` for local (postgres+pgvector, redis, ollama) — local runs entirely offline once models are `ollama pull`’d.
- **Frontend** (`Vercel → Render`): Angular standalone, `proxy.conf.json` locally, `nginx.conf`+`vercel.json` rewrites in cloud. The dashboard’s “top jobs to review” is already 3-across full-width (`md:grid-cols-3`) with `vercel.json` SPA fallback.
- **OpenClaw**: sidecar, never source-of-truth; Gateway on `127.0.0.1:18789`, sandboxed exec, `jobs/tracker/prep` SKILL.md specs map strictly to `Bearer` + `refresh` flows and explicit `threshold_met` semantics.

---

## 15. Notable Fixes Wired Into This Revision

LLM wait fallout, cold-start, and scraper freezes that the codebase now handles automatically:

- **[Errno 429] HTTP Too Many Requests now survives** via `BaseAgent` + `CircuitBreaker` with hourly freeze + exponential backoff, visible as `scraper_runs.frozen_until` + `estimated_failed` structure logging — not a crash.
- **Stuck-at-30% on resume upload** — single LLM call with 300s `wait_for` → keyword/heuristic fallback on timeout, progress_pct `5→30→70→85→100` + live `elapsed` + `fallback` flag on the SSE stream.
- **“Dismissed but still in Review” + invisible-blue card** — per-user `DismissedJob` + feed-dismiss guard + refused tracked-dismiss + stale-auto_discovered prune + varied review palette (amber/green pills).
- **Long-lived scrape hangs & missing counter** — `LINKEDIN_DETAIL_CAP=30` + 30s `new_page()` rebuild + 45m overall run ceiling; `scraper_runs.jobs_new` finally writes via `rowcount or 0` after the `ON CONFLICT DO NOTHING` bulk, with per-source `content_dupes_skipped` and `500` → `SELECT 1` health fallback.
- **Expired-token UX** — 401 interceptor now refreshes the 15m access token automatically using the 7-day `refresh_token` (7-day `Cookie` dance in `auth.py:refresh_token`), retrying once before redirecting to `/login`.

---

*End of architecture. Generated 2026-09-14 from the live `main` tree. Configuration surface is `config.py` + `constants.py`; remote behavior is `main.py:lifespan` + `scraper_pool.py:BlockedError` + `camoufox_pool.py:humanize`.*

