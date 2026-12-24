#!/usr/bin/env bash
# Job Hunter — one-click local launcher (macOS / Linux).
# First run builds the Docker images and pulls Ollama models (10–20 min on
# a normal laptop). Later runs start in seconds.
set -e

# Work no matter where the file is launched from (terminal or double-click)
cd "$(dirname "$0")"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'

echo
echo "  ╔═══════════════════════════════════════╗"
echo "  ║   Job Hunter — one-click local run    ║"
echo "  ╚═══════════════════════════════════════╝"
echo

# --- 1. Prerequisites -----------------------------------------------------
if ! command -v docker >/dev/null 2>&1; then
  echo -e "${RED}Docker is not installed.${NC}"
  echo "  → macOS: brew install --cask docker   (or https://www.docker.com/products/docker-desktop/)"
  echo "  → Linux: apt install docker.io docker-compose-v2"
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo -e "${RED}Docker is installed but not running.${NC}"
  echo "  → Open Docker Desktop and wait for the whale icon to say 'Engine running'." 
  echo "    (macOS menu bar / Windows tray icon), then re-run this script."
  exit 1
fi

if ! docker compose version >/dev/null 2>&1; then
  echo -e "${RED}Docker Compose v2 is missing.${NC}"
  echo "  → Use Docker Desktop (bundles compose) or: sudo apt install docker-compose-v2"
  exit 1
fi

# --- 2. First-run .env with fresh secrets ----------------------------------
if [ ! -f .env ]; then
  echo -e "${YELLOW}No .env found — creating it from .env.example with random secrets.${NC}"
  cp .env.example .env
  if command -v openssl >/dev/null 2>&1; then
    JWT=$(openssl rand -hex 32)
    CRON=$(openssl rand -hex 32)
  else
    JWT=$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')
    CRON=$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')
  fi
  perl -pi -e "s/^JWT_SECRET=.*/JWT_SECRET=$JWT/; s/^CRON_SECRET=.*/CRON_SECRET=$CRON/" .env
  echo "  → wrote .env  (JWT_SECRET + CRON_SECRET generated). Safe to commit nothing: .env is git-ignored."
else
  echo "  → using existing .env"
fi

# --- 3. Build & start ------------------------------------------------------
echo -e "${YELLOW}Building images if needed and starting all services…${NC}"
echo -e "${YELLOW}(First run: Docker image build + Ollama model download can take a while —)
${NC}"

jobhunter_tag=""
if [ -f .env ]; then
  jobhunter_tag=$(grep -E '^JOBHUNTER_IMAGE_TAG=' .env | tail -1 | cut -d= -f2- | tr -d '"' | tr -d "'" | xargs)
fi
if [ -n "$jobhunter_tag" ] && [ "$jobhunter_tag" != "local" ]; then
  echo -e "${YELLOW}Using GHCR images (tag: ${jobhunter_tag}) — pulling backend, worker, frontend…${NC}"
  docker compose pull backend worker frontend
  docker compose up -d
else
  docker compose up -d --build
fi
docker compose --profile update build updater

# --- 4. Wait for health ----------------------------------------------------
echo
echo -e "${YELLOW}Waiting for the backend to become healthy…${NC}"
ok=0
for i in $(seq 1 120); do
  if curl -fs --max-time 5 http://localhost:8000/api/v1/health >/dev/null 2>&1; then
    ok=1; break
  fi
  sleep 5
done

if [ "$ok" = "1" ]; then
  echo
  echo -e "  ${GREEN}✔  Job Hunter is up and running!${NC}"
  echo
  echo "     UI:        http://localhost:8080/login   (ADMIN_EMAIL / ADMIN_PASSWORD from .env)"
  echo "     Health:    http://localhost:8000/api/v1/health"
  echo
  echo "     Stop with: docker compose down   (data is kept)"
  echo "     Logs:      docker compose logs -f backend"
  echo
  command -v open    >/dev/null 2>&1 && open http://localhost:8080
  command -v xdg-open >/dev/null 2>&1 && xdg-open http://localhost:8080 >/dev/null 2>&1 &
else
  echo -e "${RED}Backend did not become healthy in time.${NC}"
  echo "  Run these to see what happened:"
  echo "    docker compose ps"
  echo "    docker compose logs --tail 50 backend"
  exit 1
fi