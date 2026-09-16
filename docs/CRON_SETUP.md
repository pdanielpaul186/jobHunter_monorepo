# Per-User Cron — Free Services Guide

The scraper is now **decoupled** from the API. The API process never scrapes
itself; a separate worker does the heavy work, triggered by an external cron
every 15 min that checks each user's `scrape_times + scrape_timezone`.

```
User sets 08:00,20:00 IST in Settings
  → stored in users.preferences {scrape_enabled, scrape_times, scrape_timezone}
External cron every 15 min hits POST /api/v1/cron/tick (X-Cron-Secret)
  → server finds due users (within 15 min window, not already run today)
  → PATCH users.last_scrape_trigger_at
  → builds queries only from due users' primary_skills/roles/locations
  → run_daily_scrape(source) → scoring pipeline → email digests
```

## Option A — GitHub Actions (recommended, 100% free)

1. Set secrets in GitHub repo: `Settings → Secrets`:
   - `API_URL` = `https://your-api.onrender.com` (no trailing slash)
   - `CRON_SECRET` = same as `CRON_SECRET` env var on Render
2. Workflow `.github/workflows/cron.yml` already ticks `*/15 * * * *` via `POST /api/v1/cron/tick`.
3. Manual run: `Actions → Per-user scrape tick → Run workflow`.

## Option B — Render Cron Job (free, same image)

`render.yaml` now defines two services:
- `jobhunter-api` (web) with `ENABLE_SCHEDULER=False`, `EXTERNAL_CRON_ENABLED=True`
- `jobhunter-scraper-tick` (cron, `*/15 * * * *`) → `python worker.py --tick`

Deploy with Blueprint; the cron job shares the same image + DB and runs isolated.

## Option C — cron-job.org (free, no GitHub)

1. Create account at https://cron-job.org
2. Create job:
   - URL: `https://your-api.onrender.com/api/v1/cron/tick`
   - Schedule: Every 15 minutes
   - Request method: POST, headers: `X-Cron-Secret: <your secret>`, body `{}`
3. Save → test → shows `{"due":1,"triggered":true}` when a user is due.

## Option D — Supabase pg_cron (free if on Supabase)

If `pg_cron` + `pg_net` extensions are enabled (Supabase Pro free tier includes):

```sql
select cron.schedule(
  'jobhunter-tick',
  '*/15 * * * *',
  $$
  select net.http_post(
    url:='https://your-api.onrender.com/api/v1/cron/tick',
    headers:='{"X-Cron-Secret":"<secret>","Content-Type":"application/json"}'::jsonb,
    body:='{}'::jsonb
  );
  $$
);
```

## Option E — Local cron / QStash

```bash
# local crontab
*/15 * * * * /usr/bin/curl -fsS -X POST -H "X-Cron-Secret: $CRON_SECRET" https://api.example.com/api/v1/cron/tick

# Upstash QStash (free 500 msgs/day) — publish to the same endpoint
```

## Per-user settings

- `GET /api/v1/users/me/scrape-schedule` → `{enabled, times, timezone}`
- `PUT /api/v1/users/me/scrape-schedule` → `{enabled?, times?: ["08:00"], timezone?: "Asia/Kolkata"}`
- Settings → Job preferences → “Scrape schedule” now exposes this.

## Manual triggers (admin)

- `POST /api/v1/jobs/scrape/trigger?source=linkedin` (admin token, cooldown 10 min, `?force=true` bypass)
- `POST /api/v1/cron/run?user_email=a@b.com&source=naukri` (X-Cron-Secret)

## Worker CLI (direct, no HTTP)

```bash
python worker.py --tick              # due users only
python worker.py --once              # all users, once
python worker.py --user a@b.com      # single user
python worker.py --loop --interval 900  # daemon loop 15 min
docker compose run worker python worker.py --tick
```

## Security

- Set `CRON_SECRET` to a long random string (`openssl rand -hex 32`) in both API and cron caller.
- `GET /api/v1/cron/status` (admin) shows `due_now` for debugging.
- `ENABLE_SCHEDULER=False` disables the old in-process APScheduler so only the external tick runs.
