# Job Hunter — Local-First Autonomous Job Search & Tracking System

A local-first, open-source multi-agent app to discover jobs, score against skills, build tailored resumes, prepare for interviews, and track applications — without LinkedIn logins or paid APIs. **Runs entirely in Docker on your machine.**

## Features

### Core Capabilities
- **Job Fetching**: LinkedIn Guest API + Naukri public search (no login)
- **Skill Extraction**: Free-form LLM extraction from job descriptions and resume PDFs/DOCX
- **Semantic Scoring**: 60% embedding similarity + 40% LLM coverage → 0-100 score per user
- **Threshold Alerts**: Per-user configurable threshold → email digest
- **Resume Builder**: Jinja2 templates → PDF (WeasyPrint) + DOCX (python-docx), tailored per job
- **Interview Prep**: Gap analysis → curated learning resources + weekly study plan
- **Application Tracking**: Kanban: `discovered → applied → interview → offered / rejected`
- **Per-User Cron**: Each user sets `scrape_times` + `timezone` in Settings → worker runs every 15 min for due users

### Architecture (Local Only)
```
Angular (http://localhost:8080) ←→ FastAPI (http://localhost:8000) ←→ Postgres + pgvector (pgvector/pgvector:pg16)
                                        ↑                     ↑
                                   Worker (loop)        Ollama (11434) + Redis
```
- **Models**: Local Ollama (`nomic-embed-text`, `phi3:mini`, `llama3.2:3b`, `qwen2.5:7b` on-demand) or Groq fallback
- **Orchestration**: APScheduler disabled in API; `worker` container loops every 15 min checking per-user `scrape_times`
- **Scraping**: Playwright + stealth, fresh context per request, Weibull delays (2-8s), rate limits 60/hr LI / 20/hr Naukri
- **Freeze Logic**: 403/429 → freeze source 1hr, exponential backoff, logged in `scraper_runs`

## Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | FastAPI, Python 3.11+, SQLAlchemy 2.0, Pydantic v2 |
| Frontend | Angular 18+, TypeScript, RxJS, Tailwind CSS, Angular Material (spinner only) |
| Database | Postgres 16 + pgvector (Docker) |
| Models | Ollama local (or Groq if `LLM_BACKEND=groq`) |
| Scraping | Playwright + camoufox + stealth |
| Scheduling | `worker.py --loop` (per-user `scrape_times` + `scrape_timezone`) |
| Email | SMTP (Mailjet/Gmail/any) |
| Local Run | Docker Compose (6 services) |

## Documentation

| Doc | Description |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | System overview, multi-agent flow, data model, scoring pipeline |
| [Local Deployment](docs/deployment.md) | **Detailed local infra, step-by-step Docker setup, verification & troubleshooting** |
| [Legacy Cloud Deploy](docs/deploy.md) | Previous Render + Vercel + Supabase guide (now disabled) |
| [Per-User Cron Setup](docs/CRON_SETUP.md) | Worker tick, free cron options (GitHub Actions, cron-job.org, pg_cron) |

> Browse all docs in [`docs/`](docs/) — start with [Local Deployment](docs/deployment.md) to run on your machine.

## Project Structure
```
job-hunter/
├── landing/                        # Static site: marketing (`index.html`) + docs (`docs.html`)
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI, CORS, lifespan
│   │   ├── config.py               # Settings (reads .env from root + backend/.env)
│   │   ├── database/               # models, session (pgvector)
│   │   ├── api/v1/                 # auth, users, jobs, applications, resume, interview, cron
│   │   ├── agents/                 # fetchers, scoring, resume builder, interview prep
│   │   ├── services/               # model_client, scraper_pool, scheduler (per-user)
│   │   └── worker/                 # (unused, see backend/worker.py)
│   ├── worker.py                   # Standalone scraper: --once / --tick / --loop
│   ├── requirements.txt
│   └── Dockerfile                  # playwright + python
├── frontend/
│   ├── src/app/                    # features: dashboard, review, job-detail, applications, resume, prep, settings, processes
│   ├── nginx.conf                  # proxies /api → backend:8000, SPA fallback
│   └── Dockerfile                  # multi-stage node → nginx
├── docs/                           # ← see Documentation table above
├── docker-compose.yml              # postgres + redis + ollama + backend + worker + frontend
├── run.sh / run.command            # one-click start (macOS/Linux)
├── run.ps1                         # one-click start (Windows PowerShell)
├── .env.example                    # template copied by the launchers (real secrets generated)
├── init-pgvector.sql
└── README.md
```

## Prerequisites
- Docker + Docker Compose v2 (`docker compose version`)
- 8 GB RAM free (Ollama models ~5 GB)
- Ports free: 5432 (pg), 6379 (redis), 8000 (api), 8080 (ui), 11434 (ollama)

## Quick Start (Local Docker)

### One-click (recommended)

Double-click **`run.command`** (macOS) or right-click **`run.ps1`** → *Run with PowerShell* (Windows), or run:

```bash
./run.sh        # macOS / Linux
./run.ps1       # Windows PowerShell
```

The launcher does everything automatically:

1. Checks Docker Desktop is installed **and running** (prints a hint if not)
2. Creates `.env` from `.env.example` with **fresh random `JWT_SECRET` / `CRON_SECRET`** if it doesn't exist (so nothing shared contains weak or real secrets)
3. Runs `docker compose up -d --build` (builds images + pulls Ollama models)
4. Waits for the backend health check, then opens the browser

> **First run is 10–20 min** on a normal laptop (Docker image build + ~4 GB of local LLM models). Later runs start in seconds. The configured bootstrap admin is created automatically.

### Manual

```bash
git clone <repo>
cd "Job Hunter"

cp .env.example .env
# Edit .env: set JWT_SECRET (openssl rand -hex 32), SMTP if you want emails, GROQ_API_KEY for cloud fallback

docker compose up --build -d
# Wait ~30s for pg + ollama healthy, backend migrations auto-run

docker compose logs -f backend      # should show "Application startup complete"
open http://localhost:8080          # Angular UI (via nginx → backend:8000)
open http://localhost:8000/api/v1/health  # {"status":"healthy", ...}

# The configured admin is created automatically on backend startup.
# Set ADMIN_EMAIL / ADMIN_PASSWORD / ADMIN_NAME in .env, then login at:
# http://localhost:8080/login

# Pull Ollama models (first time, inside ollama container)
docker exec jobhunter-ollama ollama pull nomic-embed-text
docker exec jobhunter-ollama ollama pull phi3:mini
docker exec jobhunter-ollama ollama pull llama3.2:3b
# qwen2.5:7b pulled on-demand for interview prep

# Worker runs automatically (loop every 15 min). Manual triggers:
docker exec jobhunter-backend curl -s -X POST http://localhost:8000/api/v1/jobs/scrape/trigger?source=linkedin -H "Authorization: Bearer <token>"
# or via worker directly
docker exec jobhunter-worker python worker.py --tick
docker exec jobhunter-worker python worker.py --user you@example.com --source naukri
```

Stop:
```bash
docker compose down        # keep data
docker compose down -v     # wipe postgres/redis/ollama data
```

The named Docker volumes persist data when containers are restarted from Docker
Desktop or with `docker compose down`. Use `docker compose down -v` only when
you intentionally want to erase the database, Redis data, and downloaded models.
Admin bootstrap is idempotent: restarts do not create duplicates or reset the
existing admin password.

## Configuration (.env)

Key vars (see `.env.example`):
```
DATABASE_URL=postgresql+asyncpg://postgres:postgres@postgres:5432/jobhunter  # overridden to @postgres in compose
JWT_SECRET=<openssl rand -hex 32>
CORS_ORIGINS=["http://localhost:4200","http://localhost:8080"]
REGISTRATION_MODE=open        # open = anyone can register, invite = needs code, closed = admin only
ADMIN_EMAIL=admin@example.com
ADMIN_PASSWORD=<strong-local-password>
ADMIN_NAME=Administrator
CRON_SECRET=<rand>            # used by worker tick via X-Cron-Secret header
ENABLE_SCHEDULER=False        # false → API doesn't run APScheduler (worker does)
EXTERNAL_CRON_ENABLED=True    # true → API skips scheduler, worker loop handles it
SCHEDULER_TIMEZONE=Asia/Kolkata
SCRAPE_DEADLINE=08:00,20:00    # fallback if per-user times not set
LLM_BACKEND=ollama            # or groq
OLLAMA_BASE_URL=http://ollama:11434  # in docker, http://ollama:11434; host dev http://localhost:11434
SMTP_*                        # optional email digests
```

Per-user scrape schedule is set in UI: **Settings → Scrape schedule** (`enabled`, `times` like `08:00,20:00`, `timezone`). Worker tick every 15 min checks each user's local time.

## API Endpoints (v1, all local)

- `POST /api/v1/auth/register` / `POST /api/v1/auth/login` / `POST /api/v1/auth/refresh` / `GET /api/v1/auth/me`
- `GET /api/v1/jobs` (filtered, paginated, scored) / `GET /api/v1/jobs/{id}` / `POST /api/v1/jobs/{id}/dismiss`
- `POST /api/v1/jobs/scrape/trigger?source=&force` (admin)
- `GET /api/v1/jobs/scraper/status` / `GET /api/v1/jobs/scraper/runs`
- `POST /api/v1/cron/tick` (X-Cron-Secret) — per-user due check + scrape
- `GET /api/v1/users/me/scrape-schedule` / `PUT /api/v1/users/me/scrape-schedule`
- `GET /api/v1/applications/kanban` / `PATCH /api/v1/applications/{id}`
- `POST /api/v1/resume/upload` (SSE progress) / `GET /api/v1/resume/versions`
- `GET /api/v1/interview-prep/{job_id}`

## UI Routes

| Route | Purpose |
|-------|---------|
| `/dashboard` | Stats, Needs action, Top to review |
| `/review` | Below threshold, filter + pagination |
| `/jobs/:id` | Job detail, match/missing, track/dismiss |
| `/applications` | Kanban, drag + move menu, filter, modal timeline |
| `/resume` | 3-step: Upload → Skills → Preview |
| `/prep/:jobId` | Gaps, resources (checklist), weekly plan |
| `/processes` | Pipeline health, trigger scrapers, recent runs |
| `/settings` | Profile, Job prefs, Scrape schedule, Danger zone |

## Data & Migrations

`backend/app/database/session.py` runs `CREATE EXTENSION vector` + `Base.metadata.create_all` + `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` on startup. No manual migration needed. To wipe: `docker compose down -v`.

## Troubleshooting

- **Login fails / 403 Admin required**: Set `REGISTRATION_MODE=open` in `.env` and `docker compose up -d --force-recreate backend`
- **500 column users.last_scrape_trigger_at does not exist**: `docker exec jobhunter-postgres psql -U postgres -d jobhunter -c "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_scrape_trigger_at TIMESTAMP;"` then restart backend
- **CORS error on 8080**: Ensure `.env` `CORS_ORIGINS` includes `http://localhost:8080`
- **Ollama 404 / no embedding**: Pull models via `docker exec jobhunter-ollama ollama list` and `ollama pull ...`
- **No jobs appear**: Trigger manually: `POST /jobs/scrape/trigger` as admin, check `/processes` for `FROZEN` or `scraper_runs`
- **Frontend shows blank**: `docker compose logs frontend`, `docker compose logs backend --tail 50`

## Removed (Local-Only)

- `render.yaml` and `Dockerfile.cloud` removed
- `frontend/vercel.json` removed (nginx handles `/api` → `backend:8000`)
- `.github/workflows/cron.yml` + `deploy.yml` → `.disabled` (worker loop replaces external cron)

## CI and release branch

| Workflow | When | What |
|----------|------|------|
| [CI](.github/workflows/ci.yml) | Pull requests **into `release`**, pushes to `dev` | Frontend production build, backend pytest smoke + import check, landing snapshot validation, Docker image build (CI args) |
| [Release](.github/workflows/release.yml) | Push to `release` | Build gate, source zip, and [GHCR](https://github.com/pdanielpaul186?tab=packages) Docker images |
| [Publish GHCR](.github/workflows/publish-ghcr.yml) | Called from Release | `backend` + `frontend` images to `ghcr.io/pdanielpaul186/jobhunter-monorepo/` |

## Pre-built Docker images (GHCR)

Each **release** publishes application images to GitHub Container Registry so you can run locally **without building** backend/frontend (Postgres, Redis, Ollama still pull as today).

| Image | Use |
|-------|-----|
| `ghcr.io/pdanielpaul186/jobhunter-monorepo/backend` | `backend` + `worker` services |
| `ghcr.io/pdanielpaul186/jobhunter-monorepo/frontend` | `frontend` (nginx UI) |

**Quick start from a release zip:**

```bash
cp .env.example .env
# Edit secrets, then set the tag from the GitHub release page:
echo 'JOBHUNTER_IMAGE_TAG=latest' >> .env   # or v0.1.0.42

docker compose pull backend worker frontend
docker compose up -d
```

Or use `./run.sh` / `run.ps1` — they detect `JOBHUNTER_IMAGE_TAG` in `.env` and pull instead of `--build`.

**Developers:** leave `JOBHUNTER_IMAGE_TAG` unset (compose uses tag `local` and `docker compose up --build` as before).

Public repo → images are public; `docker pull` needs no login. Private forks require `docker login ghcr.io` with a PAT that has `read:packages`.

**Branch protection on `release` (recommended):**

1. **Settings → Branches → Add rule** for `release`.
2. Enable **Require a pull request before merging** (so changes flow via PR, not only direct push).
3. Enable **Require status checks to pass** and select **`Build / build`** (reusable workflow job name shown on PRs). If you do not see it yet, open any PR into `release` once and wait for CI to finish—the check appears after the first run.
4. Pushes that land on `release` still run the **Release** workflow; its `build` job must pass before a GitHub Release is created. Production images run `camoufox fetch` during the backend Docker build; the publish workflow supplies `secrets.GITHUB_TOKEN` as a BuildKit secret so GitHub’s API rate limit does not 403. Branch CI sets `SKIP_CAMOUFOX_FETCH=1`. Locally, if `camoufox fetch` 403s: `export GITHUB_TOKEN=$(gh auth token)` then `DOCKER_BUILDKIT=1 docker build --secret id=github_token,env=GITHUB_TOKEN .`

## License

MIT
