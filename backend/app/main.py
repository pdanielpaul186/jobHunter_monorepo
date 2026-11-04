from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import asyncio
import structlog

from app.config import get_settings
from app.database.session import init_db, ensure_bootstrap_admin, close_db
from app.api.v1 import jobs, applications, resume, interview, users, health, auth, cron
from app.services.scheduler import start_scheduler, shutdown_scheduler

settings = get_settings()

structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.add_log_level,
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(
        20 if not settings.DEBUG else 10
    ),
)

logger = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.services.scraper_pool import scraper_pool
    from app.services.camoufox_pool import camoufox_pool

    logger.info("starting_up", version=settings.APP_VERSION)
    try:
        await init_db()
        await ensure_bootstrap_admin()
    except Exception as e:
        logger.error(
            "db_init_failed_app_will_run_degraded",
            error=str(e),
            hint="Check DATABASE_URL: on Render use Supabase POOLER (Transaction, 6543, *.pooler.supabase.com?pgbouncer=true), not direct db.*.supabase.co (IPv6).",
        )

    async def _warm_browsers():
        try:
            await scraper_pool.start()
        except Exception as e:
            logger.warning("scraper_pool_start_failed", error=str(e))
        try:
            await camoufox_pool.start()
        except Exception as e:
            logger.warning("camoufox_pool_start_failed", error=str(e))

    asyncio.create_task(_warm_browsers())

    if getattr(settings, "ENABLE_SCHEDULER", True) and not getattr(
        settings, "EXTERNAL_CRON_ENABLED", False
    ):
        try:
            await start_scheduler()
        except Exception as e:
            logger.warning("scheduler_start_failed", error=str(e))
    else:
        logger.info("scheduler_skipped", reason="external_cron_or_disabled")
    yield
    try:
        await shutdown_scheduler()
    except Exception:
        pass
    try:
        await camoufox_pool.stop()
    except Exception:
        pass
    try:
        await scraper_pool.stop()
    except Exception:
        pass
    try:
        await close_db()
    except Exception:
        pass
    logger.info("shutting_down")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    debug=settings.DEBUG,
    lifespan=lifespan,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = structlog.processors.TimeStamper(fmt="iso")
    logger.info("request_start", method=request.method, path=request.url.path)
    response = await call_next(request)
    logger.info(
        "request_end",
        method=request.method,
        path=request.url.path,
        status=response.status_code,
    )
    return response


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(
        "unhandled_exception", path=request.url.path, error=str(exc), exc_info=True
    )
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


app.include_router(health.router, prefix=settings.API_V1_PREFIX)
app.include_router(auth.router, prefix=settings.API_V1_PREFIX)
app.include_router(users.router, prefix=settings.API_V1_PREFIX)
app.include_router(jobs.router, prefix=settings.API_V1_PREFIX)
app.include_router(applications.router, prefix=settings.API_V1_PREFIX)
app.include_router(resume.router, prefix=settings.API_V1_PREFIX)
app.include_router(interview.router, prefix=settings.API_V1_PREFIX)
app.include_router(cron.router, prefix=settings.API_V1_PREFIX)


@app.get("/")
async def root():
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs": "/docs" if settings.DEBUG else "disabled",
    }
