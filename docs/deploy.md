# Deploy — cloud-primary for 5–6 users (~$7/mo)

## Stack

| Piece | Service | Cost |
|---|---|---|
| API (FastAPI + Chromium) | Render Starter 2 GB | $7/mo |
| Frontend (Angular) | Vercel Hobby | $0 |
| Postgres + pgvector | Supabase free 500 MB | $0 |
| LLM chat | Groq free | $0 |
| Embeddings | HF Inference free (or disabled) | $0 |
| Email | Mailjet (already configured) | $0 |
| Cron | GitHub Actions | $0 |

Local remains fully functional (`docker compose up -d` with Ollama).

## 1. Supabase DB

1. Create Supabase project → SQL Editor → run:

```sql
create extension if not exists vector;
create extension if not exists "pgcrypto";
```

2. Copy connection string (URI) → use as `DATABASE_URL` in Render.
   Migrations run automatically at boot via `init_db` in `app/database/session.py`.

## 2. Groq + HF keys

- Groq: https://console.groq.com → API Keys → create → `GROQ_API_KEY`
- HF (optional, for vector search): https://huggingface.co/settings/tokens → read token → `HF_API_TOKEN`
  If empty and `EMBEDDINGS_ENABLED=False`, keyword/tag matching still scores jobs; only semantic `GET /jobs/search?q=` is disabled.

## 3. Render API

1. Connect GitHub repo → Render → New Web Service → **from image** `ghcr.io/YOUR_GH/REPO:latest`
   On push to `main`, `.github/workflows/deploy.yml` builds `Dockerfile.cloud` (no Ollama/Camoufox, Playwright Chromium only) and pushes to GHCR; Render auto-deploys.
2. Set env vars (see `render.yaml`):

```
DEBUG=False
DATABASE_URL=postgresql+asyncpg://... (Supabase)
JWT_SECRET=<openssl rand -hex 32>
LLM_BACKEND=groq
GROQ_API_KEY=...
HF_API_TOKEN=... (optional)
EMBEDDINGS_ENABLED=True
REGISTRATION_MODE=invite
CRON_SECRET=<openssl rand -hex 32>
CORS_ORIGINS=["https://YOUR_VERCEL_URL.vercel.app"]
SMTP_* (already set for Mailjet)
SCRAPE_NAUKRI_ENABLED=False
```

3. Replace `ghcr.io/OWNER/REPO` in `render.yaml` with your repo path.
4. Health check: `/api/v1/health` now reports `ollama` field as Groq or Ollama status depending on `LLM_BACKEND`.

## 4. Vercel frontend

1. Import repo in Vercel → framework Angular → build succeeds.
2. Edit `frontend/vercel.json`: replace `YOUR_RENDER_URL.onrender.com` with your Render hostname.
   The rewrite proxies `/api/*` to Render, so no CORS is needed if `vercel.json` is used; `CORS_ORIGINS` remains as fallback.
3. Deploy → share URL with users.

## 5. Cron

GitHub Actions `cron.yml` triggers `POST /api/v1/jobs/scrape/trigger` at 02:00 + 14:00 UTC (08:00 + 20:00 IST) using `X-Cron-Secret: CRON_SECRET`.

Set repo secrets:

- `CRON_SECRET` = same as Render env
- `API_URL` = `https://YOUR_RENDER_URL.onrender.com`

Manual scrape still works from Processes page, but is rate-limited to 1/hour per user.

## 6. Registration for 5–6 users

`REGISTRATION_MODE=invite` (default in `render.yaml`):

- First user → self-registers → becomes admin (bootstrap).
- Admin creates invite codes: `POST /api/v1/auth/invite {max_uses, expires_in_days}` → share code.
- Others register with `{"email","password","name","invite_code":"CODE"}`.
- Switch to `open` or `closed` via env var without code change.

## 7. Local vs cloud

- Local: `docker compose up -d` (postgres + ollama + backend + frontend), `LLM_BACKEND=ollama` (default), both scrapers.
- Cloud: `LLM_BACKEND=groq`, Naukri disabled (Camoufox needs Firefox, too heavy for 2 GB + Akamai datacenter block is harsher). LinkedIn covers cloud; keep local for full coverage.
