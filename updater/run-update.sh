#!/usr/bin/env bash
# One-shot JobHunter updater. Runs in a sidecar container with the Docker socket.
# Pulls or builds new images while the current stack keeps serving, starts
# canary containers, and only recreates production after those canaries are healthy.
set -euo pipefail

PROJECT_DIR="${PROJECT_DIR:-$(pwd)}"
STATUS_DIR="${PROJECT_DIR}/.jobhunter-update"
STATUS_FILE="${STATUS_DIR}/status.json"
LOG_FILE="${STATUS_DIR}/updater.log"
DRY_RUN="${JOBHUNTER_UPDATE_DRY_RUN:-0}"
TARGET_TAG="${JOBHUNTER_TARGET_TAG:-}"
COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-}"
FINISHED=0
prev_tag=""

mkdir -p "$STATUS_DIR"
exec > >(tee -a "$LOG_FILE") 2>&1

cd "$PROJECT_DIR"

write_status() {
  local state="$1"
  local message="$2"
  python3 - "$STATUS_FILE" "$state" "$message" "$TARGET_TAG" <<'PY'
import json, sys, datetime
path, state, message, target = sys.argv[1:5]
payload = {
    "state": state,
    "message": message,
    "target": target or None,
    "updated_at": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
}
with open(path, "w", encoding="utf-8") as fh:
    json.dump(payload, fh)
PY
}

git_safe() {
  git -c "safe.directory=${PROJECT_DIR}" -c "safe.directory=*" "$@"
}

set_env_tag() {
  local tag="$1"
  python3 - "$tag" <<'PY'
import pathlib, sys
tag = sys.argv[1]
path = pathlib.Path(".env")
if not path.exists():
    example = pathlib.Path(".env.example")
    path.write_text(example.read_text(encoding="utf-8") if example.exists() else "", encoding="utf-8")
lines = path.read_text(encoding="utf-8").splitlines()
out = []
found = False
for line in lines:
    stripped = line.lstrip("# ").strip()
    if stripped.startswith("JOBHUNTER_IMAGE_TAG="):
        out.append(f"JOBHUNTER_IMAGE_TAG={tag}")
        found = True
    else:
        out.append(line)
if not found:
    out.append(f"JOBHUNTER_IMAGE_TAG={tag}")
path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY
}

restore_env_tag() {
  if [ -n "$prev_tag" ]; then
    set_env_tag "$prev_tag" || true
    export JOBHUNTER_IMAGE_TAG="$prev_tag"
  fi
}

cleanup_canaries() {
  docker rm -f jobhunter-backend-canary jobhunter-frontend-canary >/dev/null 2>&1 || true
}

fail() {
  restore_env_tag
  write_status "failed" "$1"
  echo "ERROR: $1"
  cleanup_canaries
  FINISHED=1
  exit 1
}

on_exit() {
  local code=$?
  cleanup_canaries
  if [ "$FINISHED" = "1" ]; then
    return
  fi
  restore_env_tag
  if [ "$code" -ne 0 ]; then
    write_status "failed" "Updater stopped unexpectedly. Current containers were left running."
  fi
}
trap on_exit EXIT

compose() {
  if [ -n "$COMPOSE_PROJECT_NAME" ]; then
    docker compose -p "$COMPOSE_PROJECT_NAME" "$@"
  else
    docker compose "$@"
  fi
}

wait_exec_health() {
  local container="$1"
  local cmd="$2"
  local i
  for i in $(seq 1 60); do
    if docker exec "$container" sh -c "$cmd" >/dev/null 2>&1; then
      return 0
    fi
    sleep 3
  done
  return 1
}

wait_prod_health() {
  local i
  for i in $(seq 1 60); do
    if docker exec jobhunter-backend curl -fs --max-time 5 http://localhost:8000/api/v1/health >/dev/null 2>&1 \
      && docker exec jobhunter-frontend wget -qO- http://127.0.0.1/health >/dev/null 2>&1; then
      return 0
    fi
    sleep 3
  done
  return 1
}

echo "JobHunter updater starting"
write_status "starting" "Updater container is running. Current services stay up."

if ! docker info >/dev/null 2>&1; then
  fail "Docker socket is not available inside the updater."
fi

if [ -z "$TARGET_TAG" ]; then
  TARGET_TAG=$(curl -fsSL --max-time 15 \
    -H "Accept: application/vnd.github+json" \
    https://api.github.com/repos/pdanielpaul186/jobHunter_monorepo/releases/latest \
    | sed -n 's/.*"tag_name":[[:space:]]*"\([^"]*\)".*/\1/p' | head -1 || true)
fi
if [ -z "$TARGET_TAG" ]; then
  TARGET_TAG="latest"
fi
echo "Target release: ${TARGET_TAG}"

if [ -f .env ]; then
  prev_tag=$(grep -E '^JOBHUNTER_IMAGE_TAG=' .env | tail -1 | cut -d= -f2- | tr -d '"' | tr -d "'" | xargs || true)
fi
prev_backend_id=$(docker inspect -f '{{.Image}}' jobhunter-backend 2>/dev/null || true)
prev_frontend_id=$(docker inspect -f '{{.Image}}' jobhunter-frontend 2>/dev/null || true)
prev_backend_ref=$(docker inspect -f '{{.Config.Image}}' jobhunter-backend 2>/dev/null || true)
prev_frontend_ref=$(docker inspect -f '{{.Config.Image}}' jobhunter-frontend 2>/dev/null || true)

write_status "fetching" "Downloading ${TARGET_TAG} while the current app keeps running."

used_ghcr=0
if docker pull "ghcr.io/pdanielpaul186/jobhunter-monorepo/backend:${TARGET_TAG}" \
  && docker pull "ghcr.io/pdanielpaul186/jobhunter-monorepo/frontend:${TARGET_TAG}"; then
  used_ghcr=1
  # Keep .env on the previous tag until cutover succeeds. Compose reads the
  # exported tag for pull/canary/recreate.
  export JOBHUNTER_IMAGE_TAG="$TARGET_TAG"
  compose pull backend worker frontend || fail "GHCR pull failed after the images were found."
else
  echo "GHCR pull failed; building from source instead."
  write_status "building" "GHCR images were unavailable for this machine. Building from source while the current app keeps running."
  if [ -d .git ]; then
    if [ -n "$(git_safe status --porcelain)" ]; then
      echo "Working tree has local changes; rebuilding the current checkout without switching branches."
    else
      git_safe fetch origin release --tags || git_safe fetch origin --tags || true
      if git_safe rev-parse --verify "refs/tags/${TARGET_TAG}" >/dev/null 2>&1; then
        git_safe checkout "$TARGET_TAG"
      elif git_safe rev-parse --verify origin/release >/dev/null 2>&1; then
        git_safe checkout release || git_safe checkout -B release origin/release
        git_safe pull --ff-only origin release || true
      fi
    fi
  fi
  export JOBHUNTER_IMAGE_TAG="${prev_tag:-local}"
  export APP_VERSION="$TARGET_TAG"
  compose build backend worker frontend || fail "Source rebuild failed. Current containers were left running."
fi

write_status "canary" "Starting temporary containers from the new build. Production is still serving."
cleanup_canaries

compose run -d --no-deps --name jobhunter-backend-canary backend \
  || fail "Could not start the backend canary. Current containers were left running."
if ! wait_exec_health jobhunter-backend-canary "curl -fs --max-time 5 http://localhost:8000/api/v1/health"; then
  fail "New backend failed health checks. Current containers were left running."
fi

compose run -d --no-deps --name jobhunter-frontend-canary frontend \
  || fail "Could not start the frontend canary. Current containers were left running."
if ! wait_exec_health jobhunter-frontend-canary "wget -qO- http://127.0.0.1/health"; then
  fail "New frontend failed health checks. Current containers were left running."
fi

if [ "$DRY_RUN" = "1" ]; then
  cleanup_canaries
  write_status "dry_run_ok" "Canaries became healthy. Dry run stopped before replacing production."
  echo "Dry run complete."
  FINISHED=1
  exit 0
fi

write_status "cutting_over" "New build is healthy. Replacing app containers now."
cleanup_canaries

rollback() {
  write_status "rolling_back" "New containers failed health checks. Restoring the previous build."
  restore_env_tag
  if [ -n "$prev_backend_id" ] && [ -n "$prev_backend_ref" ]; then
    docker tag "$prev_backend_id" "$prev_backend_ref" || true
  fi
  if [ -n "$prev_frontend_id" ] && [ -n "$prev_frontend_ref" ]; then
    docker tag "$prev_frontend_id" "$prev_frontend_ref" || true
  fi
  compose up -d --no-deps --no-build --force-recreate backend worker frontend || true
}

if [ "$used_ghcr" = "1" ]; then
  set_env_tag "$TARGET_TAG"
fi

if ! compose up -d --no-deps --no-build --force-recreate backend worker frontend; then
  rollback
  fail "Could not recreate production containers. Rollback attempted."
fi

if wait_prod_health; then
  python3 - "$STATUS_DIR/installed.json" "$TARGET_TAG" <<'PY'
import json, sys, datetime
path, version = sys.argv[1:3]
payload = {
    "version": version,
    "updated_at": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
}
with open(path, "w", encoding="utf-8") as fh:
    json.dump(payload, fh)
PY
  write_status "completed" "Updated to ${TARGET_TAG}. App containers are healthy."
  echo "Update complete."
  FINISHED=1
  exit 0
fi

rollback
fail "Production health checks failed after cutover. Previous build was restored."
