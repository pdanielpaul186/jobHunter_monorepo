#!/bin/bash
# Job Hunter — "stuck app" restart helper (macOS double-click or terminal).
#
# Use this whenever the app is stuck, unresponsive, or just won't reload:
#   1. tears down ALL containers + the compose network (fresh "pods"),
#   2. rebuilds the images and starts everything from scratch,
#   3. waits until the backend is healthy, then opens the UI.
#
# Your database is KEPT by default. Flags:
#   ./restart.command --wipe    also delete the database volume (erases ALL data)
#   ./restart.command --prune   additionally delete unused/dangling images
#   ./restart.command --help
cd "$(dirname "$0")"
set -euo pipefail

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'

WIPE=0
PRUNE=0
for arg in "$@"; do
  case "$arg" in
    --wipe|-w) WIPE=1 ;;
    --prune)   PRUNE=1 ;;
    --help|-h)
      sed -n '2,12p' "$0"
      exit 0
      ;;
    *) echo -e "${RED}Unknown flag: $arg${NC}"; exit 1 ;;
  esac
done

echo
echo "  ╔═══════════════════════════════════════╗"
echo "  ║  Job Hunter — fresh restart            ║"
echo "  ╚═══════════════════════════════════════╝"
echo

if [ ! -f .env ]; then
  echo -e "${RED}No .env found.${NC}"
  echo "  First run? Use run.command / run.sh once — it creates .env, builds,"
  echo "  and pulls the AI models. This script is for restarting an existing install."
  exit 1
fi

# --- 0. Make sure Docker is actually running ---------------------------------
docker_reachable() { docker info >/dev/null 2>&1; }

if ! docker_reachable; then
  echo -e "${YELLOW}Docker isn't responding. Trying to (re)start Docker Desktop…${NC}"
  if [ "$(uname -s)" = "Darwin" ]; then
    osascript -e 'tell application "Docker" to quit' >/dev/null 2>&1 || true
    sleep 3
    open -a Docker
  else
    sudo systemctl start docker 2>/dev/null || true
  fi
  ok=0
  for i in $(seq 1 60); do
    if docker_reachable; then ok=1; break; fi
    sleep 2
  done
  if [ "$ok" = "0" ]; then
    echo -e "${RED}Docker still won't start.${NC}"
    echo "  → macOS: open Docker Desktop and wait for 'Engine running', then run me again."
    echo "  → Linux:  sudo systemctl status docker"
    exit 1
  fi
  echo -e "${GREEN}Docker is back.${NC}"
fi

# --- 1. Tear everything down (fresh pods) ------------------------------------
echo -e "${YELLOW}Stopping and removing all containers (data volume kept)…${NC}"
if [ "$WIPE" = "1" ]; then
  echo -e "${RED}--wipe: also deleting volumes → ALL app data will be erased!${NC}"
fi
if [ "$WIPE" = "1" ]; then
  docker compose down --remove-orphans --timeout 20 -v || true
else
  docker compose down --remove-orphans --timeout 20 || true
fi

if [ "$PRUNE" = "1" ]; then
  echo -e "${YELLOW}Pruning dangling images…${NC}"
  docker image prune -f || true
fi

# --- 2. Rebuild + start fresh ------------------------------------------------
echo -e "${YELLOW}Rebuilding images and starting all services…${NC}"
echo -e "${YELLOW}(Image build can take a few minutes — this is a rebuild, not from zero.)${NC}"
docker compose up -d --build

# --- 3. Wait for health ------------------------------------------------------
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
  echo -e "  ${GREEN}✔  Job Hunter restarted cleanly!${NC}"
  echo
  echo "     UI:        http://localhost:8080"
  echo "     Health:    http://localhost:8000/api/v1/health"
  echo
  echo "     If containers are healthy but the browser still shows errors,"
  echo "     hard-refresh with Cmd+Shift+R."
  echo
  command -v open    >/dev/null 2>&1 && open http://localhost:8080
  command -v xdg-open >/dev/null 2>&1 && xdg-open http://localhost:8080 >/dev/null 2>&1 &
else
  echo -e "${RED}Backend did not become healthy in time.${NC}"
  echo "  Diagnose with:"
  echo "    docker compose ps"
  echo "    docker compose logs --tail 100 backend"
  exit 1
fi