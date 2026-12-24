"""Check GitHub Releases against the running build and apply updates."""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from typing import Any, Optional

import httpx
import structlog
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.deps import get_current_admin_user, get_current_user
from app.config import get_settings
from app.database.models import User
from app.utils.docker_engine import (
    docker_available,
    in_docker,
    runtime_info,
    start_updater_container,
)
from app.utils.versioning import is_newer, normalize_version

settings = get_settings()
router = APIRouter(prefix="/updates", tags=["updates"])
logger = structlog.get_logger()

GITHUB_LATEST = (
    "https://api.github.com/repos/pdanielpaul186/jobHunter_monorepo/releases/latest"
)
RELEASES_PAGE = "https://github.com/pdanielpaul186/jobHunter_monorepo/releases/latest"
CACHE_TTL_SECS = 900

_cache: dict[str, Any] = {"at": 0.0, "payload": None}


class ApplyRequest(BaseModel):
    dry_run: bool = False


def _installed_paths() -> list[Path]:
    return [
        Path("/update-status/installed.json"),
        _host_project_dir() / ".jobhunter-update" / "installed.json",
    ]


def read_installed_version() -> Optional[str]:
    for path in _installed_paths():
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                version = (data.get("version") or "").strip()
                if version:
                    return version
            except Exception:
                continue
    progress = read_progress()
    if progress.get("state") == "completed" and progress.get("target"):
        return str(progress["target"]).strip()
    return None


def _usable_version(value: Optional[str]) -> Optional[str]:
    raw = (value or "").strip()
    if raw.lower() in {"", "local", "dev"}:
        return None
    return raw


def current_build_id() -> str:
    candidates: list[str] = []
    for value in (
        getattr(settings, "JOBHUNTER_IMAGE_TAG", None),
        read_installed_version(),
        settings.APP_VERSION,
    ):
        usable = _usable_version(value)
        if usable:
            candidates.append(usable)
    if not candidates:
        return "0.1.0"
    newest = candidates[0]
    for candidate in candidates[1:]:
        if is_newer(candidate, newest):
            newest = candidate
    return newest


def _host_project_dir() -> Path:
    return Path(__file__).resolve().parents[4]


def _status_paths() -> list[Path]:
    paths = [
        Path("/update-status/status.json"),
        _host_project_dir() / ".jobhunter-update" / "status.json",
    ]
    return paths


def read_progress() -> dict[str, Any]:
    for path in _status_paths():
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
    return {"state": "idle", "message": "No update is running.", "target": None}


def write_progress(state: str, message: str, target: Optional[str] = None) -> None:
    payload = {"state": state, "message": message, "target": target}
    for path in _status_paths():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload), encoding="utf-8")
            return
        except Exception:
            continue


async def _fetch_latest_release() -> Optional[dict[str, Any]]:
    now = time.time()
    if _cache["payload"] and now - float(_cache["at"]) < CACHE_TTL_SECS:
        return _cache["payload"]
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(
                GITHUB_LATEST,
                headers={"Accept": "application/vnd.github+json"},
            )
            if resp.status_code != 200:
                logger.warning("update_check_http", status=resp.status_code)
                return _cache["payload"]
            data = resp.json()
            payload = {
                "tag_name": data.get("tag_name"),
                "name": data.get("name"),
                "html_url": data.get("html_url") or RELEASES_PAGE,
                "published_at": data.get("published_at"),
                "body": (data.get("body") or "")[:800],
            }
            _cache["at"] = now
            _cache["payload"] = payload
            return payload
    except Exception as e:
        logger.warning("update_check_failed", error=str(e)[:200])
        return _cache["payload"]


async def _status_payload() -> dict[str, Any]:
    current = current_build_id()
    latest = await _fetch_latest_release()
    latest_tag = (latest or {}).get("tag_name") or ""
    available = bool(latest_tag) and is_newer(latest_tag, current)
    runtime = await runtime_info()
    progress = read_progress()
    can_apply = bool(
        runtime.get("docker_socket") and runtime.get("updater_image_ready")
    ) or (not in_docker() and (_host_project_dir() / "update.sh").is_file())
    return {
        "current_version": current,
        "current_normalized": normalize_version(current),
        "latest_version": latest_tag or None,
        "latest_normalized": normalize_version(latest_tag) if latest_tag else None,
        "update_available": available,
        "release_url": (latest or {}).get("html_url") or RELEASES_PAGE,
        "release_name": (latest or {}).get("name"),
        "published_at": (latest or {}).get("published_at"),
        "notes": (latest or {}).get("body") or "",
        "check_ok": latest is not None,
        "image_tag": getattr(settings, "JOBHUNTER_IMAGE_TAG", None) or "local",
        "runtime": runtime,
        "progress": progress,
        "self_update_supported": can_apply,
        "self_update_hint": (
            "JobHunter will start a temporary updater container, keep the current "
            "app running until the new build is healthy, then replace the app "
            "containers and remove the updater."
        ),
    }


@router.get("/status")
async def update_status(current_user: User = Depends(get_current_user)):
    return await _status_payload()


@router.get("/progress")
async def update_progress(current_user: User = Depends(get_current_user)):
    progress = read_progress()
    runtime = await runtime_info()
    updater_running = False
    if runtime.get("docker_socket"):
        from app.utils.docker_engine import inspect_container

        info = await inspect_container("jobhunter-updater")
        updater_running = bool(info and (info.get("State") or {}).get("Running"))
    return {**progress, "updater_running": updater_running}


@router.post("/apply")
async def update_apply(
    body: ApplyRequest = ApplyRequest(),
    current_user: User = Depends(get_current_admin_user),
):
    status = await _status_payload()
    if not status["update_available"] and not body.dry_run:
        raise HTTPException(status_code=409, detail="Already on the latest release.")

    progress = read_progress()
    in_progress = {
        "starting",
        "fetching",
        "building",
        "canary",
        "cutting_over",
        "rolling_back",
    }
    if progress.get("state") in in_progress:
        updater_running = False
        runtime = status["runtime"]
        if runtime.get("docker_socket"):
            from app.utils.docker_engine import inspect_container

            info = await inspect_container("jobhunter-updater")
            updater_running = bool(info and (info.get("State") or {}).get("Running"))
        if updater_running:
            raise HTTPException(status_code=409, detail="An update is already running.")
        write_progress(
            "failed",
            "Previous update stopped before finishing. You can start it again.",
            progress.get("target"),
        )

    target = status["latest_version"] or "latest"
    write_progress("starting", "Starting the updater.", target)

    runtime = status["runtime"]
    if runtime.get("docker_socket") and runtime.get("project_dir"):
        try:
            started = await start_updater_container(
                project_dir=runtime["project_dir"],
                compose_project=runtime.get("compose_project") or "jobhunter_monorepo",
                target_tag=target,
                dry_run=body.dry_run,
            )
        except Exception as e:
            write_progress("failed", str(e), target)
            raise HTTPException(status_code=503, detail=str(e)) from e
        return {
            "started": True,
            "mode": "updater_container",
            "dry_run": body.dry_run,
            "target": target,
            "container": started["name"],
            "detail": status["self_update_hint"],
        }

    script = _host_project_dir() / "update.sh"
    if not in_docker() and script.is_file():
        subprocess.Popen(
            ["bash", str(script)],
            cwd=str(_host_project_dir()),
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {
            "started": True,
            "mode": "host_process",
            "dry_run": False,
            "target": target,
            "detail": "Started update.sh as a background process on this machine.",
        }

    write_progress("failed", "Automatic update is not available on this install.", target)
    raise HTTPException(
        status_code=503,
        detail=(
            "Automatic update needs the Docker socket mounted into the API "
            "container and the jobhunter-updater image built."
        ),
    )
