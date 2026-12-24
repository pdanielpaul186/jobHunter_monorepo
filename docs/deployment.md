# Deployment — Local (Docker) — Detailed Steps & Infra

> **Scope:** Local-only deployment. Cloud artifacts (`render.yaml`, `Dockerfile.cloud`, `frontend/vercel.json`) have been removed, and `.github/workflows/*.disabled` stay off. Everything runs via `docker-compose.yml` on a single machine.

---

## 1. Infra Overview

```
┌─────────────┐      :8080       ┌─────────────────┐      :8000      ┌──────────────────┐
│  Browser    │ ───────────────► │ frontend (nginx)│ ──────────────► │ backend (FastAPI)│
└─────────────┘                  │ :80 → /api proxy│                 │  :8000           │
                                 └─────────────────┘                 └────────┬─────────┘
                                                                              │ :5432 / :6379 / :11434
                                              ┌────────────────┐              ├────────► postgres:16 + pgvector
                                              │ worker (loop)  │ ─────────────┤          redis:7
                                              │  —tick 15min   │              └────────► ollama:latest
                                              └────────────────┘                         (nomic-embed-text, phi3:mini, llama3.2:3b)
                                 ┌─────────────────┐
                                 │ ollama-init     │  one-shot curl → pull models
                                 └─────────────────┘
```

### Services (docker-compose.yml, 6 + 1 init)

| Service | Image | Container | Ports (host→container) | Volumes | Healthcheck |
|---|---|---|---|---|---|
| **postgres** | `pgvector/pgvector:pg16` | `jobhunter-postgres` | `5432:5432` | `postgres_data:/var/lib/postgresql/data`, `./init-pgvector.sql` | `pg_isready -U postgres` 5s |
| **redis** | `redis:7-alpine` | `jobhunter-redis` | `6379:6379` | `redis_data:/data` | `redis-cli ping` |
| **ollama** | `ollama/ollama:latest` | `jobhunter-ollama` | `11434:11434` | `ollama_data:/root/.ollama` | `ollama list` 30s |
| **ollama-init** | `curlimages/curl:8.5.0` | `jobhunter-ollama-init` | — | — | `restart: "no"` — waits for `http://ollama:11434/api/tags` then `POST /api/pull` for `nomic-embed-text`, `phi3:mini`, `llama3.2:3b` |
| **backend** | `Dockerfile` (python 3.12 + playwright + stealth) | `jobhunter-backend` | `8000:8000` | — | `curl -f http://localhost:8000/api/v1/health` 30s |
| **worker** | same `Dockerfile` | `jobhunter-worker` | — | — | `command: ["python","worker.py","--loop","--interval","900"]` — per-user tick every 15 min |
| **frontend** | `frontend/Dockerfile` (node:20 build → nginx:alpine) | `jobhunter-frontend` | `8080:80` | — | `wget -qO- http://localhost/health` |

**Volumes:** `postgres_data`, `redis_data`, `ollama_data` (persist across `down`; `down -v` wipes).

**Network:** default bridge `job-hunter_default`; `frontend` → `backend:8000`, `backend/worker` → `postgres:5432` / `redis:6379` / `ollama:11434`.

---

## 2. Host Requirements

| Item | Minimum | Recommended | Notes |
|---|---|---|---|
| **OS** | macOS 13+, Ubuntu 22.04+, Windows 11 WSL2 | Ubuntu 22.04 | Docker Desktop 4.20+ or Docker Engine 24+ |
| **CPU** | 4 cores | 8 cores | Playwright + Ollama embeddings |
| **RAM** | 8 GB free | 16 GB | `postgres` 512 MB + `ollama` 4-6 GB + `backend` 1 GB + browser |
| **Disk** | 20 GB free | 40 GB | `ollama_data` ~5 GB/models + `postgres_data` grows with jobs; `docker system df` to monitor |
| **Docker** | `docker --version` ≥ 24, `docker compose version` = v2.x | — | `compose` v2 (`docker compose` not `docker-compose`) |
| **Ports free** | `5432`, `6379`, `8000`, `8080`, `11434` | — | `lsof -i :8000` to check; change in `docker-compose.yml` if conflict |

**Check:**
```bash
docker --version && docker compose version
docker system df
lsof -i :5432 -i :6379 -i :8000 -i :8080 -i :11434 || ss -tlnp | grep -E '5432|6379|8000|8080|11434'
```

---

## 3. Env File

### 3.1 Create

```bash
git clone <repo>
cd "Job Hunter"
cp .env.example .env
cp .env backend/.env   # host fallback for `uvicorn` outside docker (optional)
```

### 3.2 Must-set for local

| Var | Local value | How to generate | Notes |
|---|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@postgres:5432/jobhunter` | fixed (compose override) | `docker-compose.yml` forces this for `backend`/`worker` regardless of `.env`; keep `DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/jobhunter` in `.env` for `uvicorn` on host |
| `JWT_SECRET` | `<hex 32>` | `openssl rand -hex 32` | same for `CRON_SECRET` (local can reuse) |
| `CRON_SECRET` | `<hex 32>` | `openssl rand -hex 32` | `X-Cron-Secret` header for `POST /api/v1/cron/tick` |
| `LLM_BACKEND` | `ollama` | — | `groq` fallback needs `GROQ_API_KEY` |
| `OLLAMA_BASE_URL` | `http://ollama:11434` (docker) / `http://localhost:11434` (host) | — | compose sets to `http://ollama:11434` |
| `REGISTRATION_MODE` | `open` | — | `open` = anyone registers; `invite` needs code; `closed` = admin only |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` / `ADMIN_NAME` | — | — | Bootstrap admin created once at backend startup |
| `ENABLE_SCHEDULER` / `EXTERNAL_CRON_ENABLED` | `False` / `True` | — | `False/True` = worker loop handles per-user `scrape_times`; `True/False` = legacy APScheduler in API |
| `CORS_ORIGINS` | `["http://localhost:4200","http://localhost:8080","http://127.0.0.1:4200","http://127.0.0.1:8080"]` | — | 4200 = `ng serve`, 8080 = nginx |
| `GROQ_API_KEY` / `HF_API_TOKEN` | optional | Groq console / HF tokens | leave empty for pure local; `EMBEDDINGS_ENABLED=False` disables vector search |
| `SMTP_*` | optional | Mailjet/Gmail | digests disabled if empty |

**Patch already applied by repo:** `CORS` includes `8080`, `JWT/CRON` generated, `ENABLE False/EXTERNAL True`, `REGISTRATION open`.

**Verify:**
```bash
grep -E "DATABASE_URL|JWT_SECRET|CRON_SECRET|LLM_BACKEND|ENABLE|CORS" .env | head -10
```

---

## 4. Step-by-Step — Run Locally

### 4.1 One-command (recommended)

```bash
# 1. env
cp .env.example .env
# edit .env → set JWT_SECRET/CRON_SECRET if `change-me` remains:
#   sed -i '' "s/change-me-to-a-long-random-secret/$(openssl rand -hex 32)/" .env  # macOS
#   # or Linux: sed -i ...

# 2. build + start (first time ~5-10 min: playwright + npm build + ollama pull)
docker compose up --build -d

# 3. tail logs
docker compose logs -f backend
# expect: "db_migrate_done" → "scheduler_skipped external_cron_or_disabled" → "Application startup complete" → "scraper_pool_started" → "camoufox_pool_started"

# 4. wait for health (30s)
until curl -fs http://127.0.0.1:8000/api/v1/health >/dev/null; do sleep 2; echo "waiting backend..."; done
curl -s http://127.0.0.1:8000/api/v1/health | jq
# {"status":"healthy","database":"healthy","ollama":"healthy"}

curl -s -I http://127.0.0.1:8080 | head -1
# HTTP/1.1 200 OK

# 5. pull Ollama models (if ollama-init skipped or new model needed)
docker exec jobhunter-ollama ollama list
docker exec jobhunter-ollama ollama pull nomic-embed-text
docker exec jobhunter-ollama ollama pull phi3:mini
docker exec jobhunter-ollama ollama pull llama3.2:3b
# qwen2.5:7b auto-pulled on first Interview Prep

# 6. open UI
open http://localhost:8080          # nginx → backend:8000
open http://localhost:8000/api/v1/health

# 7. login with the bootstrap admin
# Set ADMIN_EMAIL / ADMIN_PASSWORD in .env before starting Docker.
# The backend creates that account once and preserves it across restarts.
# UI: http://localhost:8080/login
# Existing API registration remains available for additional users:
curl -s -X POST http://127.0.0.1:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@example.com","password":"AdminPass123","name":"Admin"}' | jq
# Then login:
curl -s -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@example.com","password":"AdminPass123"}' | jq
# → {"access_token": "...", "refresh_token": "..."}

# 8. per-user scrape schedule (optional, default 08:00,20:00 Asia/Kolkata)
# Settings → Scrape schedule → times + timezone → Save
# or API:
# TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/v1/auth/login ... | jq -r .access_token)
# curl -s -X PUT http://127.0.0.1:8000/api/v1/users/me/scrape-schedule \
#   -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
#   -d '{"enabled":true,"times":["08:00","20:00"],"timezone":"Asia/Kolkata"}' | jq

# 9. trigger scrape (admin)
# UI: /processes → Trigger LinkedIn / Naukri
# API:
# curl -s -X POST "http://127.0.0.1:8000/api/v1/jobs/scrape/trigger?source=linkedin" -H "Authorization: Bearer $TOKEN" | jq
# Worker also ticks every 15 min for users whose local time is within 15 min of their scrape_times:
# docker exec jobhunter-worker python worker.py --tick
# docker exec jobhunter-worker python worker.py --once          # global now
# docker exec jobhunter-worker python worker.py --user admin@example.com --source naukri

# 10. verify jobs
# curl -s http://127.0.0.1:8000/api/v1/jobs/scraper/runs?limit=5 -H "Authorization: Bearer $TOKEN" | jq
# curl -s "http://127.0.0.1:8000/api/v1/jobs?threshold_met=false&page_size=5" -H "Authorization: Bearer $TOKEN" | jq
```

### 4.2 Dev mode (host, no Docker frontend)

```bash
# backend on host (uses backend/.env → localhost:5432, needs local postgres or Supabase)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
# in another terminal:
cd frontend
npm ci
npm run start  # ng serve → http://localhost:4200 (proxy.conf.json → http://127.0.0.1:8000)
```

### 4.3 Update code

Preferred: sign in as admin and use **Update now** on the in-app banner. The API inspects the running Compose project, starts `jobhunter-updater`, pulls or builds the new images while the current containers keep serving, health-checks canary containers, then recreates `backend`/`worker`/`frontend` and removes the updater.

```bash
# First-time / after pulling this feature:
docker compose --profile update build updater
docker compose up -d --build backend frontend

# Manual fallback:
./update.sh
# or
git pull
docker compose up --build -d
```

### 4.4 Stop

```bash
docker compose down        # keep volumes
docker compose down -v     # WIPES postgres_data/redis_data/ollama_data — all jobs, users, models
docker system prune -f
```

---

## 5. Verify Checklist

```bash
docker ps                          # 6 running: postgres, redis, ollama, backend, worker, frontend
docker compose logs backend --tail 20 | grep -E "startup complete|healthy|scraper_pool"
curl -s http://127.0.0.1:8000/api/v1/health | jq '.status,.database,.ollama'  # healthy
curl -s http://127.0.0.1:8080 | head -5  # <!doctype html>
docker exec jobhunter-ollama ollama list  # nomic-embed-text, phi3:mini, llama3.2:3b
docker exec jobhunter-postgres psql -U postgres -d jobhunter -c "\dt"  # tables exist
```

**Test Kanban + Table + Timeline:**
```bash
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/v1/auth/login -H "Content-Type: application/json" -d '{"email":"admin@example.com","password":"AdminPass123"}' | jq -r .access_token)
curl -s http://127.0.0.1:8000/api/v1/applications/kanban -H "Authorization: Bearer $TOKEN" | jq '.[0].count'
curl -s "http://127.0.0.1:8000/api/v1/applications?page=1&page_size=5&sort=updated" -H "Authorization: Bearer $TOKEN" | jq '.total'
APP_ID=$(curl -s "http://127.0.0.1:8000/api/v1/applications?page=1&page_size=1" -H "Authorization: Bearer $TOKEN" | jq -r '.applications[0].id')
curl -s http://127.0.0.1:8000/api/v1/applications/$APP_ID/history -H "Authorization: Bearer $TOKEN" | jq length
```

---

## 6. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `docker: command not found` | Docker not installed | Install Docker Desktop / Docker Engine 24+ |
| `port is already allocated` | 5432/6379/8000/8080/11434 in use | `lsof -i :8000` → kill or change `ports:` in `docker-compose.yml` |
| `curl: (7) Failed to connect to 127.0.0.1:8000` | backend not healthy | `docker compose logs backend --tail 50` → check `DATABASE_URL` / `JWT_SECRET` / `ollama` |
| `403 Admin required` on register | `REGISTRATION_MODE=invite` with users existing | Set `.env` `REGISTRATION_MODE=open` → `docker compose up -d --force-recreate backend` |
| `500 column users.last_scrape_trigger_at does not exist` | old image without migration | `docker compose build backend && docker compose up -d --force-recreate backend` <br>or `docker exec jobhunter-postgres psql -U postgres -d jobhunter -c "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_scrape_trigger_at TIMESTAMP;"` |
| `ImportError: cannot import name 'InviteCode'` | old image | `docker compose build backend` |
| `CORS error` on `http://localhost:8080` | missing origin | `.env` `CORS_ORIGINS` must include `http://localhost:8080` → recreate backend |
| `422 Invalid email` (`admin@local.test`) | pydantic `EmailStr` rejects `.test` TLD | Use `admin@example.com` / `admin@local.example.com` |
| `ollama: unhealthy` / `404` on `/api/tags` | models not pulled | `docker exec jobhunter-ollama ollama pull nomic-embed-text` (repeat for `phi3:mini`, `llama3.2:3b`) |
| `No jobs` after scrape | rate-limited / frozen | `/processes` shows `FROZEN` → wait 1h or `POST /jobs/scrape/trigger?force=true` as admin |
| `Frontend blank` | stale Safari cache or nginx not proxying | Hard-refresh, then `docker compose logs frontend`. Missing `.js` files must 404; `/api` must proxy to `backend:8000`. |
| `worker: no users due` | no schedule match | `GET /users/me/scrape-schedule` → set `08:00,20:00` + check `docker exec jobhunter-worker python worker.py --once` |

---

## 7. Infra Details & Notes

- **Migrations:** `backend/app/database/session.py` on boot runs `CREATE EXTENSION vector`, `Base.metadata.create_all`, and `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` (e.g., `last_scrape_trigger_at`, `show_archived`). No `alembic` needed; wipe with `down -v`.
- **LLM fallback:** `GROQ_API_KEY` set + `LLM_BACKEND=groq` uses Groq; else `ollama`. `EMBEDDINGS_ENABLED=False` disables `BAAI/bge-small-en-v1.5` HF call, keeps keyword scoring.
- **Scraping:** Playwright `chromium` via `scraper_pool` (fresh context, Weibull 2-8s, stealth). Rate limits `60/hr` LinkedIn, `20/hr` Naukri; `403/429` → freeze 1h. Logs in `scraper_runs`.
- **Per-user cron:** `worker` loop `900s` checks `users.preferences {scrape_enabled, scrape_times, scrape_timezone}` vs `now` in `ZoneInfo`; `POST /api/v1/cron/tick` with `X-Cron-Secret` also triggers (used previously by GitHub Actions, now local).
- **Frontend proxy:** dev `frontend/proxy.conf.json` (`/api → http://127.0.0.1:8000`) for `ng serve`; prod `frontend/nginx.conf` (`/api/ → http://backend:8000`, `1800s` timeout, `client_max_body 20m`, SPA `try_files`).
- **Supabase note:** Local uses `pgvector/pgvector:pg16` at `postgres:5432`. To use Supabase again, set `DATABASE_URL=postgresql://postgres.<ref>:<pass>@aws-0-<region>.pooler.supabase.com:6543/postgres` and remove compose `DATABASE_URL` overrides for `backend`/`worker`.
- **Security:** Keep `.env` out of git (already `.gitignore`'d). Use `openssl rand -hex 32` for `JWT_SECRET` + `CRON_SECRET`.
- **Removed cloud files:** `render.yaml`, `Dockerfile.cloud`, and `frontend/vercel.json` are gone. `.github/workflows/*.disabled` stay unused.
