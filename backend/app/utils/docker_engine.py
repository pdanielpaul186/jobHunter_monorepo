"""Talk to the local Docker Engine over the Unix socket."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

import httpx
import structlog

logger = structlog.get_logger()

DOCKER_SOCK = "/var/run/docker.sock"
UPDATER_IMAGE = "jobhunter-updater:local"
UPDATER_NAME = "jobhunter-updater"


def docker_available() -> bool:
    return Path(DOCKER_SOCK).exists()


def in_docker() -> bool:
    return Path("/.dockerenv").exists() or os.environ.get("JOBHUNTER_IN_DOCKER") == "1"


def _client() -> httpx.AsyncClient:
    transport = httpx.AsyncHTTPTransport(uds=DOCKER_SOCK)
    return httpx.AsyncClient(transport=transport, base_url="http://docker", timeout=30.0)


async def inspect_container(name: str) -> Optional[dict[str, Any]]:
    if not docker_available():
        return None
    try:
        async with _client() as client:
            resp = await client.get(f"/containers/{name}/json")
            if resp.status_code != 200:
                return None
            return resp.json()
    except Exception as e:
        logger.warning("docker_inspect_failed", name=name, error=str(e)[:200])
        return None


async def image_exists(image: str) -> bool:
    if not docker_available():
        return False
    try:
        async with _client() as client:
            resp = await client.get(f"/images/{quote(image, safe='')}/json")
            return resp.status_code == 200
    except Exception as e:
        logger.warning("docker_image_lookup_failed", image=image, error=str(e)[:200])
        return False


async def runtime_info() -> dict[str, Any]:
    """Read Compose labels and image tags from the running backend container."""
    info: dict[str, Any] = {
        "in_docker": in_docker(),
        "docker_socket": docker_available(),
        "updater_image_ready": False,
        "project_dir": None,
        "compose_project": None,
        "backend_image": None,
        "frontend_image": None,
    }
    backend = await inspect_container("jobhunter-backend")
    frontend = await inspect_container("jobhunter-frontend")
    if backend:
        labels = (backend.get("Config") or {}).get("Labels") or {}
        info["project_dir"] = labels.get("com.docker.compose.project.working_dir")
        info["compose_project"] = labels.get("com.docker.compose.project")
        info["backend_image"] = (backend.get("Config") or {}).get("Image")
    if frontend:
        info["frontend_image"] = (frontend.get("Config") or {}).get("Image")
    info["updater_image_ready"] = await image_exists(UPDATER_IMAGE)
    return info


async def start_updater_container(
    *,
    project_dir: str,
    compose_project: str,
    target_tag: str,
    dry_run: bool = False,
) -> dict[str, Any]:
    if not docker_available():
        raise RuntimeError("Docker socket is not mounted in the API container.")
    if not await image_exists(UPDATER_IMAGE):
        raise RuntimeError(
            "Updater image is missing. From the JobHunter folder run: "
            "docker compose --profile update build updater"
        )

    async with _client() as client:
        existing = await client.get(f"/containers/{UPDATER_NAME}/json")
        if existing.status_code == 200:
            state = ((existing.json().get("State") or {}).get("Status") or "").lower()
            if state == "running":
                raise RuntimeError("An update is already running.")
            await client.delete(f"/containers/{UPDATER_NAME}?force=true")

        payload = {
            "Image": UPDATER_IMAGE,
            "Env": [
                f"COMPOSE_PROJECT_NAME={compose_project}",
                f"JOBHUNTER_TARGET_TAG={target_tag}",
                f"JOBHUNTER_UPDATE_DRY_RUN={'1' if dry_run else '0'}",
                f"PROJECT_DIR={project_dir}",
            ],
            "WorkingDir": project_dir,
            "HostConfig": {
                "AutoRemove": True,
                "Binds": [
                    f"{DOCKER_SOCK}:{DOCKER_SOCK}",
                    # Mount at the host path so Compose bind mounts resolve on Docker Desktop.
                    f"{project_dir}:{project_dir}",
                ],
            },
        }
        created = await client.post(f"/containers/create?name={UPDATER_NAME}", json=payload)
        if created.status_code not in (200, 201):
            raise RuntimeError(f"Could not create updater container: {created.text[:300]}")
        container_id = created.json().get("Id")
        started = await client.post(f"/containers/{container_id}/start")
        if started.status_code not in (200, 204):
            raise RuntimeError(f"Could not start updater container: {started.text[:300]}")
        return {"id": container_id, "name": UPDATER_NAME}
