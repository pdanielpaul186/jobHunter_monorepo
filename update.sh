#!/usr/bin/env bash
# Update JobHunter to the latest GitHub release.
# Prefers GHCR images when JOBHUNTER_IMAGE_TAG is set; otherwise rebuilds from
# the release branch / current checkout. Rolls back if health checks fail.
set -euo pipefail
cd "$(dirname "$0")"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'

echo
echo "  Job Hunter — update"
echo

if ! docker info >/dev/null 2>&1; then
  echo -e "${RED}Docker is not running.${NC}"
  exit 1
fi

latest_tag=""
if command -v curl >/dev/null 2>&1; then
  latest_tag=$(curl -fsSL --max-time 15 \
    -H "Accept: application/vnd.github+json" \
    https://api.github.com/repos/pdanielpaul186/jobHunter_monorepo/releases/latest \
    | sed -n 's/.*"tag_name":[[:space:]]*"\([^"]*\)".*/\1/p' | head -1)
fi
if [ -z "$latest_tag" ]; then
  echo -e "${YELLOW}Could not read the latest GitHub release; using tag 'latest'.${NC}"
  latest_tag="latest"
fi
echo "  Latest release: ${latest_tag}"

prev_tag=""
if [ -f .env ]; then
  prev_tag=$(grep -E '^JOBHUNTER_IMAGE_TAG=' .env | tail -1 | cut -d= -f2- | tr -d '"' | tr -d "'" | xargs || true)
fi

use_ghcr=0
if [ -n "$prev_tag" ] && [ "$prev_tag" != "local" ]; then
  use_ghcr=1
fi
if [ "${1:-}" = "--ghcr" ]; then
  use_ghcr=1
fi
if [ "${1:-}" = "--source" ]; then
  use_ghcr=0
fi

set_env_tag() {
  local tag="$1"
  if [ ! -f .env ]; then
    cp .env.example .env
  fi
  if grep -qE '^JOBHUNTER_IMAGE_TAG=' .env; then
    perl -pi -e "s/^JOBHUNTER_IMAGE_TAG=.*/JOBHUNTER_IMAGE_TAG=$tag/" .env
  elif grep -qE '^# JOBHUNTER_IMAGE_TAG=' .env; then
    perl -pi -e "s/^# JOBHUNTER_IMAGE_TAG=.*/JOBHUNTER_IMAGE_TAG=$tag/" .env
  else
    printf '\nJOBHUNTER_IMAGE_TAG=%s\n' "$tag" >> .env
  fi
}

wait_healthy() {
  local i
  for i in $(seq 1 60); do
    if curl -fs --max-time 5 http://localhost:8000/api/v1/health >/dev/null 2>&1; then
      return 0
    fi
    sleep 3
  done
  return 1
}

rollback() {
  echo -e "${RED}Update failed — rolling back.${NC}"
  if [ "$use_ghcr" = "1" ]; then
    if [ -n "$prev_tag" ]; then
      set_env_tag "$prev_tag"
    fi
    docker compose up -d --no-build backend worker frontend || true
  else
    docker compose up -d --build || true
  fi
  echo "  Check logs: docker compose logs --tail 80 backend frontend"
}

if [ "$use_ghcr" = "1" ]; then
  echo -e "${YELLOW}Pulling GHCR images for ${latest_tag}…${NC}"
  set_env_tag "$latest_tag"
  if ! docker compose pull backend worker frontend; then
    rollback
    exit 1
  fi
  if ! docker compose up -d --no-build backend worker frontend; then
    rollback
    exit 1
  fi
else
  echo -e "${YELLOW}Updating source and rebuilding…${NC}"
  if [ -d .git ]; then
    prev_ref=$(git rev-parse HEAD)
    git fetch origin release || git fetch origin || true
    if git rev-parse --verify origin/release >/dev/null 2>&1; then
      git checkout release || git checkout -B release origin/release
      git pull --ff-only origin release || true
    else
      git pull --ff-only || true
    fi
  fi
  if ! docker compose up -d --build; then
    if [ -n "${prev_ref:-}" ]; then
      git checkout "$prev_ref" || true
    fi
    rollback
    exit 1
  fi
fi

echo -e "${YELLOW}Waiting for health…${NC}"
if wait_healthy; then
  echo -e "${GREEN}✔  Updated to ${latest_tag}${NC}"
  echo "     UI: http://localhost:8080"
else
  rollback
  exit 1
fi
