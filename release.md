# JobHunter release notes

Changes since **v0.1.0.5**. Use this file to populate the next GitHub Release body.

## Features

### Scrape targeting and profile skill hygiene (Phase 2)
- Each resume upload auto-sets **primary skills** for scraping (at least three when the resume has enough signal): stack languages first, then tech mentioned in your resume text. Existing stars are kept; you can remove or change them on the Resume page.
- Stray **Java** tags are dropped after upload when your profile is JS/TS and your resume text does not mention Java (unless Java is a primary).
- **`GET /api/v1/users/me/scrape-plan`** exposes the next keyword/location slice and Naukri experience band (same logic as the scheduler).
- **Processes** shows a **Your next scrape** panel with those keywords and locations.
- **Job detail** clarifies that skill tags come from the posting, not your scrape keywords.

### In-app update check and self-update
- After login, the app compares the running build with the latest GitHub Release and shows a banner when a newer version is available.
- Logged-in users can open update details and the GitHub release page. Admins can click **Update now**.
- The API inspects the running Docker Compose project and starts a one-shot updater container (`jobhunter-updater`).
- The current backend, worker, and frontend keep serving while the updater pulls GHCR images or rebuilds from source.
- Temporary canary containers must pass health checks before cutover. If the new stack fails, the previous build is restored.
- The updater container is removed after the update finishes.
- Progress is shown in the app (`GET /api/v1/updates/progress`). On success the UI reloads.
- Host fallbacks remain: `./update.sh` (macOS/Linux) and `.\update.ps1` (Windows).
- `run.sh` / `run.ps1` now build the updater image as part of local startup.
- Release zips and CI now require `update.sh`, `update.ps1`, `updater/Dockerfile`, and `updater/run-update.sh`.
- GHCR backend images stamp `APP_VERSION` with the release tag.

### Applications page: today’s activity cards
- The Applications page now shows four count cards above Kanban/Table, matching the Dashboard stat style:
  1. Jobs applied today
  2. Naukri jobs applied today
  3. LinkedIn jobs applied today
  4. Jobs in discovered state today
- Clicking a card filters Kanban and Table to that category. Clicking the same card again clears the filter.
- Counts use the user’s scrape timezone for “today”. Applied counts use `applied_at`; discovered counts use jobs still in `discovered` with `created_at` today.
- Dismissed jobs are excluded. Archived jobs stay hidden unless Settings has **Show archived** enabled.
- New API: `GET /api/v1/applications/today-stats`. List filtering: `GET /api/v1/applications?today=applied|naukri|linkedin|discovered`.

### Scrape schedule with timezone and UTC
- Settings now uses time pickers, a wider timezone list, and **Use my timezone**.
- Saved schedules keep local times plus `scrape_times_utc` so the stored record stays stable if the timezone later changes.
- Processes shows the signed-in user’s scrape times, timezone, and the UTC equivalents.

### Landing site SEO and UI/UX
- Canonical URLs, favicon, Apple touch icon, Open Graph, and Twitter cards on the home, Installation, and Docs pages.
- `robots.txt` and `sitemap.xml` for the public landing pages.
- JSON-LD `SoftwareApplication` markup on the home page.
- Home page product preview tabs: ranked dashboard, Kanban pipeline, and resume tailoring.
- FAQ covering privacy, supported job platforms, and Docker requirements.
- Primary CTA now goes to the Installation guide; the GitHub release page remains available as a secondary action.
- Installation page shows prerequisite badges and a one-command quickstart (`./run.sh` / `.\run.ps1`).
- Docs and Installation code blocks have copy buttons.
- Reduced-motion support on the landing site.
- Landing copy continues to describe generic job platforms and local Docker install, with no marketing login/signup.

## Bug fixes

### Processes page showed hardcoded 8:00 AM / 8:00 PM
- Processes previously displayed global `SCRAPE_DEADLINE` / cron hours instead of the user’s saved schedule.
- Scheduler status now returns that user’s times and timezone. Any signed-in user can read their own schedule.

### Naukri scrape started on login
- API startup no longer warms Playwright/Camoufox browsers.
- Scrapers start only when **Run job scrape** is clicked or a due cron tick finds users to scrape.
- The worker tick skips browser startup when no users are due.

### Cron could fire twice in the same window
- A due scrape is skipped when `last_scrape_trigger_at` is already at or after that scheduled local time.

### Missed scrape slots after a delayed worker tick
- A user stays due for the rest of the local day until that scheduled time has been triggered.
- A late worker tick no longer skips the slot just because the original 15-minute window passed.

### Application timestamps treated as local time
- Application API timestamps are serialized as UTC.
- The Applications page parses naive timestamps as UTC so “today” filters match the user’s local day.

### Update banner stayed visible after a successful update
- After cutover, the running build is recorded in `.jobhunter-update/installed.json`.
- Update status reports the newest of `JOBHUNTER_IMAGE_TAG`, the installed stamp, and `APP_VERSION`.
- A source rebuild that leaves an older tag in `.env` no longer keeps offering the same update.
- A completed update to the latest release no longer keeps showing “update available”.

### Source update on machines that cannot pull GHCR images
- If GHCR has no matching image for the host architecture, the updater rebuilds from source.
- A dirty working tree rebuilds the current checkout without switching branches.
- Source rebuilds set `APP_VERSION` to the target release tag.
- Git commands in the updater allow the bind-mounted project directory even when file ownership differs from the container user.
- If the updater exits unexpectedly, status is marked failed so a later **Update now** can start again.

### GHCR update left the previous UI running
- Compose now maps the frontend service to `ghcr.io/pdanielpaul186/jobhunter-monorepo/frontend:${JOBHUNTER_IMAGE_TAG}`.
- An in-app GHCR update recreates the UI from the pulled frontend image.

### Failed GHCR update left `.env` on the new tag
- The updater exports the target tag for pull and canary, and writes `JOBHUNTER_IMAGE_TAG` only when cutover starts.
- Failure or rollback restores the previous tag so Compose still matches the running containers.

### Update progress treated a healthy old backend as completion
- The UI keeps polling `/updates/progress` while containers restart.
- Reload happens only after the updater reports `completed`.

## Cleanup

- Removed unused `Dockerfile.cloud.disabled` and `render.yaml.disabled`.
- README and `docs/deployment.md` now describe local Docker Compose as the deploy path and no longer point at those files.
- Removed the leftover `jobhunter_landing_page_specification.md` spec from the repo root.

## Upgrade notes

- Rebuild or recreate the stack so the backend can reach Docker (`/var/run/docker.sock`) and the updater image exists:
  ```bash
  docker compose --profile update build updater
  docker compose up -d --build backend frontend
  ```
- Existing users keep their saved scrape times. On the next schedule save, UTC equivalents are stored.
- The first in-app update from this release needs an admin account and a running Docker Compose stack.
