from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
import httpx

from app.database.session import get_db
from app.config import get_settings
from app.schemas import HealthResponse

settings = get_settings()
router = APIRouter(prefix="/health", tags=["health"])


@router.get("", response_model=HealthResponse)
async def health_check(db: AsyncSession = Depends(get_db)):
    import structlog as _log

    # Check database
    try:
        await db.execute(text("SELECT 1"))
        db_status = "healthy"
    except Exception as e:
        _log.get_logger().warning("health_db_failed", error=str(e)[:300])
        db_status = "unhealthy"

    llm_backend = settings.LLM_BACKEND
    if llm_backend.lower() == "groq":
        try:
            import httpx as _httpx

            async with _httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(
                    "https://api.groq.com/openai/v1/models",
                    headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
                )
                llm_status = "healthy" if resp.status_code == 200 else "unhealthy"
        except Exception:
            llm_status = "unhealthy"
    else:
        llm_status = "unknown"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{settings.OLLAMA_BASE_URL}/api/tags")
                llm_status = "healthy" if resp.status_code == 200 else "unhealthy"
        except Exception:
            llm_status = "unhealthy"

    return HealthResponse(
        status="healthy" if db_status == "healthy" else "degraded",
        version=settings.APP_VERSION,
        database=db_status,
        ollama=llm_status,
        timestamp=__import__("app.utils.time", fromlist=["utcnow"]).utcnow(),
    )


@router.get("/ready")
async def readiness_check(db: AsyncSession = Depends(get_db)):
    try:
        await db.execute(text("SELECT 1"))
        return {"ready": True}
    except Exception:
        return {"ready": False}
