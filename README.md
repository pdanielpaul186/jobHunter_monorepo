# Job Hunter — 3-User Autonomous Job Search & Tracking System

A local-first, open-source multi-agent application for 3 friends to discover jobs, score against skills, build tailored resumes, prepare for interviews, and track applications — all without using main LinkedIn accounts or paying for APIs.

## Features

### Core Capabilities
- **Job Fetching**: LinkedIn Guest API + Naukri public search (no login, no main-account risk)
- **Skill Extraction**: Free-form LLM extraction from job descriptions and resume PDFs/DOCX
- **Semantic Scoring**: 60% embedding similarity + 40% LLM coverage → 0-100 score per user
- **Threshold Alerts**: Per-user configurable threshold → email (SendGrid) + WhatsApp digest
- **Resume Builder**: Jinja2 templates → PDF (WeasyPrint) + DOCX (python-docx), tailored per job
- **Interview Prep**: Gap analysis → curated learning resources + weekly study plan
- **Application Tracking**: Local-only Kanban: `discovered → applied → interview → offered / rejected`
- **WhatsApp Control**: OpenClaw Gateway on M1, 3 isolated DM sessions, skills for jobs/tracker/prep

### Architecture
```
Angular (Vercel) ←→ FastAPI (Render/local) ←→ Supabase Postgres + pgvector
                        ↑
              OpenClaw Gateway (M1, 127.0.0.1:18789)
                        ↑
                  WhatsApp (3 DMs)
```
- **Models**: Local Ollama primary (`nomic-embed-text`, `phi-3-mini-q4`, `llama-3.2-3b-q4`, `qwen2.5-7b-q4` on-demand)
- **Orchestration**: LangGraph (MIT) with Postgres checkpointer, circuit breakers per source
- **Scraping**: Playwright + stealth, fresh context per request, Weibull delays (2-8s), rate limits 10/hr LI / 20/hr Naukri
- **Freeze Logic**: 403/429 → freeze source 1hr, exponential backoff, logged in `scraper_runs`

### Anti-Blocking Strategy (Hybrid)
1. LinkedIn Guest API (`jobs-guest/jobs/api/seeMoreJobPostings/search`) — no auth
2. Naukri public search — paginated HTML + embedded JSON
3. Playwright-stealth browser automation as fallback
4. Residential proxy rotation (future, if needed)
5. Circuit breaker per source with auto-thaw

## Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | FastAPI, Python 3.11+, SQLAlchemy 2.0, Alembic, Pydantic v2 |
| Frontend | Angular 18+, TypeScript, RxJS, Angular Material |
| Database | Supabase Postgres (free) + pgvector |
| Models | Ollama local (MPS on M1), optional Groq fallback |
| Orchestration | LangGraph (MIT, self-hosted) |
| Scraping | Playwright + playwright-stealth |
| ChatOps | OpenClaw Gateway + WhatsApp channel plugin |
| Email | SendGrid free tier (100/day) |
| Deploy (prod) | Render (API), Vercel (Angular) |
| Local Dev | Docker Compose (Postgres), direct Ollama |

## Project Structure

```
job-hunter/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI app, lifespan, CORS, middleware
│   │   ├── config.py               # Settings, model configs, feature flags
│   │   ├── database/
│   │   │   ├── models.py           # SQLAlchemy models (User, Job, JobScore, Application, ResumeVersion, InterviewPrep, ScraperRun)
│   │   │   ├── session.py          # Async session, engine, Supabase pool
│   │   │   └── migrations/         # Alembic migrations
│   │   ├── api/
│   │   │   ├── v1/
│   │   │   │   ├── jobs.py         # Job CRUD, search, scoring, fetch trigger
│   │   │   │   ├── applications.py # Application state machine endpoints
│   │   │   │   ├── resume.py       # Upload, parse, generate, tailor, download
│   │   │   │   ├── interview.py    # Interview prep generation + retrieval
│   │   │   │   ├── users.py        # Profile, skills, preferences, auth
│   │   │   │   └── health.py       # Health checks, scraper status
│   │   │   └── deps.py             # Dependencies: DB, current_user, model_client, scraper_pool
│   │   ├── agents/
│   │   │   ├── base.py             # BaseAgent with circuit breaker, retry, freeze
│   │   │   ├── graph.py            # LangGraph: fetch→extract→embed→score→threshold→notify
│   │   │   ├── fetcher/
│   │   │   │   ├── linkedin_guest.py   # Guest API fetcher
│   │   │   │   ├── naukri.py           # Naukri public fetcher
│   │   │   │   └── base_fetcher.py     # Shared Playwright pool, stealth, rate limit
│   │   │   ├── scoring/
│   │   │   │   ├── skill_extractor.py  # Free-form LLM + Pydantic → skills JSONB
│   │   │   │   ├── matcher.py          # Embedding cosine + LLM re-rank
│   │   │   │   └── threshold.py        # Per-user threshold config
│   │   │   ├── resume_builder/
│   │   │   │   ├── template_engine.py  # Jinja2 + WeasyPrint + python-docx
│   │   │   │   ├── adapter.py          # Tailor resume to job description
│   │   │   │   └── formatter.py        # PDF/DOCX generation
│   │   │   └── interview_prep/
│   │   │       ├── analyzer.py     # Gap analysis: matched vs missing
│   │   │       ├── material_finder.py # Learning resources (curated + web)
│   │   │       └── planner.py      # Weekly study plan generator
│   │   ├── services/
│   │   │   ├── model_client.py     # Unified: ChatOllama + (future) ChatGroq + ONNX fallback
│   │   │   ├── scraper_pool.py     # Playwright context pool with rotation
│   │   │   ├── scheduler.py        # APScheduler: 2x/day scrape + heartbeat
│   │   │   └── notification.py     # SendGrid email + (future) WhatsApp via OpenClaw
│   │   ├── schemas/                # Pydantic request/response models
│   │   └── utils/                  # Helpers, validators, text processing
│   ├── tests/
│   ├── requirements.txt
│   ├── Dockerfile
│   ├── render.yaml
│   └── alembic.ini
├── frontend/
│   ├── src/
│   │   ├── app/
│   │   │   ├── core/               # Auth, HTTP interceptors, guards, config
│   │   │   ├── shared/             # Components (loader, error, confirm), pipes, directives
│   │   │   ├── features/
│   │   │   │   ├── dashboard/      # Job feed, filters, stats, threshold toggle
│   │   │   │   ├── job-detail/     # Job view, score breakdown, apply link, actions
│   │   │   │   ├── applications/   # Kanban board (drag-drop state transitions)
│   │   │   │   ├── resume-builder/ # Form + live preview + PDF/DOCX download
│   │   │   │   ├── interview-prep/ # Skills gap, resources, plan, progress tracking
│   │   │   │   └── settings/       # Profile, skills tree, preferences, thresholds
│   │   │   └── app.routes.ts
│   │   ├── environments/
│   │   └── styles/
│   ├── angular.json
│   ├── package.json
│   └── vercel.json
├── openclaw-skills/               # OpenClaw skills for WhatsApp control
│   ├── jobs/
│   ├── tracker/
│   └── prep/
├── docker-compose.yml             # Local: Postgres + pgvector
├── .env.example
└── README.md
```

## Database Schema (Supabase Postgres + pgvector)

```sql
-- Users (3 friends)
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email VARCHAR(255) UNIQUE NOT NULL,
    name VARCHAR(100),
    password_hash VARCHAR(255),
    resume_text TEXT,
    skills JSONB,                    -- {skill: {proficiency: 1-5, evidence: "..."}}
    preferences JSONB,               -- {locations, roles, salary_min, threshold, keywords}
    whatsapp_id VARCHAR(100) UNIQUE, -- OpenClaw sender mapping
    created_at TIMESTAMP DEFAULT NOW()
);

-- Jobs from portals
CREATE TABLE jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source VARCHAR(50),              -- 'linkedin', 'naukri'
    source_job_id VARCHAR(100),
    title VARCHAR(500),
    company VARCHAR(200),
    location VARCHAR(200),
    description TEXT,
    requirements TEXT,
    salary_min INTEGER,
    salary_max INTEGER,
    job_type VARCHAR(50),
    posted_at TIMESTAMP,
    fetched_at TIMESTAMP DEFAULT NOW(),
    skills_required JSONB,           -- Free-form extracted skills
    embedding VECTOR(768),           -- nomic-embed-text
    UNIQUE(source, source_job_id)
);

-- Per-user job scoring
CREATE TABLE job_scores (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id),
    job_id UUID REFERENCES jobs(id),
    score FLOAT,                     -- 0-100
    matched_skills JSONB,            -- {skill: {required: 5, user: 4, gap: 1}}
    missing_skills JSONB,
    threshold_met BOOLEAN,
    scored_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(user_id, job_id)
);

-- Application tracking (local-only state machine)
CREATE TABLE applications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id),
    job_id UUID REFERENCES jobs(id),
    status VARCHAR(30) DEFAULT 'discovered',
    applied_at TIMESTAMP,
    interview_scheduled_at TIMESTAMP,
    offer_received_at TIMESTAMP,
    rejected_at TIMESTAMP,
    notes TEXT,
    resume_version_id UUID REFERENCES resume_versions(id),
    cover_letter TEXT,
    UNIQUE(user_id, job_id)
);

-- Resume versions (tailored per job)
CREATE TABLE resume_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id),
    content JSONB,                   -- Structured resume data
    template_name VARCHAR(50),
    pdf_url VARCHAR(500),
    docx_url VARCHAR(500),
    generated_for_job_id UUID REFERENCES jobs(id),
    created_at TIMESTAMP DEFAULT NOW()
);

-- Interview preparation
CREATE TABLE interview_prep (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id),
    job_id UUID REFERENCES jobs(id),
    matched_skills JSONB,
    gap_skills JSONB,
    learning_resources JSONB,        -- [{skill, type, url, title, difficulty, estimated_hours}]
    study_plan JSONB,                -- Weekly breakdown with milestones
    created_at TIMESTAMP DEFAULT NOW()
);

-- Scraper health & freeze tracking
CREATE TABLE scraper_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source VARCHAR(50),
    status VARCHAR(20),              -- success, partial, failed, frozen
    jobs_found INTEGER,
    jobs_new INTEGER,
    error TEXT,
    frozen_until TIMESTAMP,
    started_at TIMESTAMP,
    completed_at TIMESTAMP
);

-- Indexes
CREATE INDEX idx_jobs_embedding ON jobs USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);
CREATE INDEX idx_job_scores_user_threshold ON job_scores (user_id, threshold_met);
CREATE INDEX idx_applications_user_status ON applications (user_id, status);
```

## Local Development Setup

### Prerequisites
- macOS (M1/M2/M3) or Linux
- Docker + Docker Compose
- Python 3.11+ (via pyenv recommended)
- Node.js 20+ (via nvm)
- Ollama: `brew install ollama && ollama serve`

### Model Pull (one-time, ~5GB total)
```bash
ollama pull nomic-embed-text      # 274MB - embeddings
ollama pull phi3:mini             # 2.3GB - skill extraction, scoring
ollama pull llama3.2:3b           # 2.0GB - resume tailoring
ollama pull qwen2.5:7b            # 4.7GB - interview prep (on-demand)
```

### Environment
```bash
cp .env.example .env
# Edit .env with:
# - DATABASE_URL=postgresql://postgres:postgres@localhost:5432/jobhunter
# - SUPABASE_URL, SUPABASE_KEY (for prod)
# - JWT_SECRET (openssl rand -hex 32)
# - SENDGRID_API_KEY (optional, for email)
# - OLLAMA_BASE_URL=http://localhost:11434
```

### Start Local Stack
```bash
# 1. Database
docker-compose up -d
# Runs: postgres:16 + pgvector on localhost:5432

# 2. Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000

# 3. Frontend
cd frontend
npm install
npm start  # http://localhost:4200

# 4. Ollama (separate terminal)
ollama serve

# 5. OpenClaw Gateway (optional, for WhatsApp)
npm i -g openclaw
openclaw onboard  # QR pair WhatsApp, bind 127.0.0.1:18789, enable auth + sandbox
# Add skills from openclaw-skills/
```

## API Endpoints (v1)

### Auth
- `POST /api/v1/auth/register` — Register (admin-only, 3 users)
- `POST /api/v1/auth/login` — JWT login
- `GET /api/v1/auth/me` — Current user profile

### Jobs
- `GET /api/v1/jobs` — Paginated, filtered, scored for current user
- `GET /api/v1/jobs/{id}` — Full job + score breakdown + prep link
- `POST /api/v1/jobs/scrape/trigger` — Manual scrape trigger (admin)
- `GET /api/v1/jobs/scraper/status` — Scraper health, freeze state

### Applications (Kanban)
- `GET /api/v1/applications` — All for current user, grouped by status
- `PATCH /api/v1/applications/{id}` — Transition: `discovered→applied→interview→offered|rejected`
- `POST /api/v1/applications/{id}/resume` — Generate tailored resume for this job

### Resume
- `POST /api/v1/resume/upload` — Upload PDF/DOCX → parse → skill tree
- `GET /api/v1/resume/versions` — List tailored versions
- `GET /api/v1/resume/versions/{id}/download?format=pdf|docx`

### Interview Prep
- `GET /api/v1/interview-prep/{job_id}` — Full prep: gaps, resources, plan
- `POST /api/v1/interview-prep/{job_id}/regenerate` — Refresh with updated skills

### Users
- `GET /api/v1/users/me/skills` — Current skill tree
- `PUT /api/v1/users/me/preferences` — Locations, roles, threshold, keywords
- `PUT /api/v1/users/me/threshold` — Score threshold (0-100)

## UI Pages (Angular)

| Route | Purpose |
|-------|---------|
| `/dashboard` | Job feed with filters, score badges, threshold toggle, scrape button |
| `/jobs/:id` | Job detail: description, requirements, score breakdown, apply link, actions |
| `/applications` | Kanban board: drag-drop between columns, notes, resume download |
| `/resume` | Upload → parse preview → skill tree editor → template selector → PDF/DOCX |
| `/prep/:jobId` | Gap analysis table, resource cards, weekly plan with progress checkboxes |
| `/settings` | Profile, skills (editable tree), preferences, threshold, WhatsApp linking |

## OpenClaw WhatsApp Skills (3 DMs)

Each friend pairs WhatsApp once → isolated session.

| Skill | Trigger | Action |
|-------|---------|--------|
| `jobs` | "jobs" / "today" | `GET /jobs?threshold_met=true` → formatted digest |
| `jobs` | "scrape" | `POST /scrape/trigger` → "Scrape started" |
| `tracker` | "move [job] to interview" | `PATCH /applications/{id}` → confirmation |
| `tracker` | "status" | `GET /applications` → Kanban summary |
| `prep` | "prep [job]" | `GET /interview-prep/{id}` → gaps + resources + plan |
| `prep` | "resume [job]" | `POST /applications/{id}/resume` → download link |

## Freeze & Recovery Logic

```python
# Per-source circuit breaker (in agents/base.py)
class SourceCircuitBreaker:
    failure_threshold = 5           # 5 consecutive 403/429/timeout
    recovery_timeout = 3600         # 1 hour freeze
    half_open_requests = 3          # Test requests after freeze

# Scheduler checks (services/scheduler.py)
async def run_scrape_job():
    for source in ["linkedin", "naukri"]:
        if await is_frozen(source):
            logger.info(f"{source} frozen until {frozen_until}, skipping")
            continue
        try:
            await scrape_source(source)
        except BlockedError:
            await freeze_source(source, hours=1)
```

## Deployment (Production)

### Render (Backend)
- `render.yaml` defines: Web Service (FastAPI), Cron Job (2x/day scrape), Postgres not used (Supabase)
- Env vars from Render dashboard
- Health check: `GET /api/v1/health`

### Vercel (Frontend)
- `vercel.json` rewrites for Angular SPA
- Build command: `npm run build`
- Output: `dist/frontend/browser`

### Supabase
- Project → SQL Editor → run migrations
- Enable `pgvector` extension
- Connection string in Render/Vercel env

## Security Notes

- **No main LinkedIn account used** — Guest API only
- **OpenClaw Gateway**: binds `127.0.0.1`, auth enabled, sandboxed exec, no public port
- **JWT**: HS256, 15min access / 7d refresh, HttpOnly cookies
- **CORS**: Restricted to Vercel domain + localhost
- **Rate limits**: 10/hr LI, 20/hr Naukri enforced in scraper pool
- **Supabase**: RLS policies per `user_id`

## Monitoring & Observability (Local UI)

- `/dashboard` shows: last scrape time, jobs found/new, frozen sources, queue depth
- `/settings` → "Scraper Health": per-source success rate, last error, freeze countdown
- `scraper_runs` table: full audit trail
- LangGraph checkpointer: inspect graph state per run (via admin endpoint)

## Roadmap

- [ ] Phase 1: API + DB + Auth + Supabase migration
- [ ] Phase 2: Scrapers (LI Guest + Naukri) + Circuit Breakers
- [ ] Phase 3: Ollama integration + Skill Extraction + Scoring Graph
- [ ] Phase 4: Resume Builder (upload → parse → tailor → PDF/DOCX)
- [ ] Phase 5: Interview Prep (gap → resources → plan)
- [ ] Phase 6: Angular UI (Dashboard, Kanban, Resume, Prep, Settings)
- [ ] Phase 7: OpenClaw Gateway + 3 WhatsApp Skills
- [ ] Phase 8: SendGrid digests, Render/Vercel deploy, E2E tests

## License

MIT — Free for personal and commercial use. Built with open-source models and tools.

## Acknowledgements

- LangGraph (MIT) for orchestration
- OpenClaw (MIT) for WhatsApp gateway
- Ollama for local model serving
- Supabase for free Postgres + pgvector
- SendGrid for free transactional email