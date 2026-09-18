from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database.session import get_db
from app.api.deps import get_current_admin_user
from app.database.models import User

settings = get_settings()
router = APIRouter(prefix="/cron", tags=["cron"])


def _verify_cron_secret(
    x_cron_secret: Optional[str] = Header(default=None), request: Request = None
):
    expected = settings.CRON_SECRET
    if not expected:
        raise HTTPException(status_code=500, detail="CRON_SECRET not configured")
    provided = (
        x_cron_secret
        or (request.headers.get("X-Cron-Secret") if request else None)
        or (request.headers.get("x-cron-secret") if request else None)
    )
    if provided != expected:
        raise HTTPException(status_code=401, detail="Invalid cron secret")


@router.get("/status")
async def cron_status(
    admin: User = Depends(get_current_admin_user), db: AsyncSession = Depends(get_db)
):
    from app.services.scheduler import get_due_users

    due = await get_due_users(db)
    users = (
        (await db.execute(select(User).where(User.is_active == True))).scalars().all()
    )
    return {
        "external_cron_enabled": getattr(settings, "EXTERNAL_CRON_ENABLED", False),
        "scheduler_enabled": getattr(settings, "ENABLE_SCHEDULER", True),
        "total_users": len(users),
        "due_now": [
            {
                "email": u.email,
                "times": (u.preferences or {}).get("scrape_times"),
                "tz": (u.preferences or {}).get("scrape_timezone"),
            }
            for u in due
        ],
        "now_utc": __import__("app.utils.time", fromlist=["utcnow"]).utcnow().isoformat(),
        "cron_secret_set": bool(settings.CRON_SECRET),
    }


@router.post("/tick")
async def cron_tick(
    background_tasks: BackgroundTasks,
    request: Request,
    x_cron_secret: Optional[str] = Header(default=None),
    db: AsyncSession = Depends(get_db),
):
    _verify_cron_secret(x_cron_secret, request)
    from app.services.scheduler import get_due_users, run_scrape_for_users

    due = await get_due_users(db)
    if not due:
        return {"detail": "No users due at this tick", "due": 0, "triggered": False}

    user_ids = [str(u.id) for u in due]

    async def _run():
        try:
            await run_scrape_for_users(user_ids)
        except Exception as e:
            import structlog

            structlog.get_logger().error("cron_tick_run_failed", error=str(e)[:300])

    background_tasks.add_task(_run)
    return {
        "detail": f"Triggered scrape for {len(due)} user(s)",
        "due": len(due),
        "triggered": True,
        "users": [u.email for u in due],
    }


@router.post("/run")
async def cron_run_now(
    background_tasks: BackgroundTasks,
    request: Request,
    user_email: Optional[str] = None,
    source: Optional[str] = None,
    x_cron_secret: Optional[str] = Header(default=None),
    db: AsyncSession = Depends(get_db),
):
    _verify_cron_secret(x_cron_secret, request)
    from app.services.scheduler import run_scrape_for_users, run_daily_scrape

    if user_email:
        result = await db.execute(select(User).where(User.email == user_email))
        user = result.scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        user_ids = [str(user.id)]

        async def _run_user():
            await run_scrape_for_users(user_ids, source_filter=source)

        background_tasks.add_task(_run_user)
        return {
            "detail": f"Triggered scrape for {user_email}",
            "source": source or "all",
        }

    async def _run_all():
        await run_daily_scrape(source)

    background_tasks.add_task(_run_all)
    return {"detail": "Triggered scrape for all users", "source": source or "all"}
