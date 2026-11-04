from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import get_settings

settings = get_settings()


def _async_url(url: str) -> str:
    from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse

    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgresql+psycopg2://"):
        url = url.replace("postgresql+psycopg2://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgresql://") and "+asyncpg" not in url:
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    parsed = urlparse(url)
    qs = [(k, v) for k, v in parse_qsl(parsed.query) if k.lower() != "pgbouncer"]
    return urlunparse(parsed._replace(query=urlencode(qs)))


def _sync_url(url: str) -> str:
    u = url.replace("+asyncpg", "")
    if u.startswith("postgres://"):
        return u.replace("postgres://", "postgresql://", 1)
    return u


def _is_pgbouncer(url: str) -> bool:
    return "pgbouncer=true" in url.lower() or "pooler.supabase.com" in url.lower()


_engine_kwargs: dict = {}
if _is_pgbouncer(settings.DATABASE_URL):
    import ssl as _ssl

    _ctx = _ssl.create_default_context()
    _ctx.check_hostname = False
    _ctx.verify_mode = _ssl.CERT_NONE
    _engine_kwargs = dict(
        poolclass=NullPool,
        pool_pre_ping=True,
        echo=settings.DEBUG,
        connect_args={
            "statement_cache_size": 0,
            "prepared_statement_cache_size": 0,
            "ssl": _ctx,
        },
    )
elif "supabase.co" in settings.DATABASE_URL.lower():
    import ssl as _ssl

    _ctx2 = _ssl.create_default_context()
    _ctx2.check_hostname = False
    _ctx2.verify_mode = _ssl.CERT_NONE
    _engine_kwargs = dict(
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_pre_ping=True,
        echo=settings.DEBUG,
        connect_args={"ssl": _ctx2},
    )
else:
    _engine_kwargs = dict(
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_pre_ping=True,
        echo=settings.DEBUG,
    )

engine = create_async_engine(
    _async_url(settings.DATABASE_URL),
    **_engine_kwargs,
)

# For migrations (sync, local Docker Postgres)
from sqlalchemy import create_engine

sync_engine = create_engine(
    _sync_url(settings.DATABASE_URL),
    poolclass=NullPool,
    echo=settings.DEBUG,
)

AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@asynccontextmanager
async def get_db_context() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db() -> None:
    from sqlalchemy import text
    from app.database.models import Base
    import re as _re

    import structlog as _structlog

    _log = _structlog.get_logger()
    _host = _re.sub(r":[^@]*@", ":***@", _async_url(settings.DATABASE_URL))
    _log.info(
        "db_connecting", url=_host, pgbouncer=_is_pgbouncer(settings.DATABASE_URL)
    )
    if "localhost" in settings.DATABASE_URL or "127.0.0.1" in settings.DATABASE_URL:
        _log.error(
            "db_url_is_localhost_on_render",
            hint="Set DATABASE_URL to Supabase pooler (Transaction, port 6543, host *.pooler.supabase.com?pgbouncer=true) in Render env vars. Direct db.*.supabase.co is IPv6-only and unreachable from Render.",
        )
    if (
        "pooler.supabase.com" not in settings.DATABASE_URL
        and "supabase.co" in settings.DATABASE_URL
    ):
        _log.warning(
            "db_not_using_pooler",
            hint="Direct db.*.supabase.co is IPv6-only on Render → Network unreachable. Switch to Transaction pooler: aws-0-*.pooler.supabase.com:6543?pgbouncer=true",
        )
    try:
        async with engine.connect() as _ext_conn:
            await _ext_conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await _ext_conn.commit()
        _log.info("vector_extension_ensured")
    except Exception as e:
        _log.warning(
            "vector_extension_create_failed",
            error=str(e)[:300],
            hint="Run CREATE EXTENSION IF NOT EXISTS vector; manually in Supabase SQL Editor (use Direct connection).",
        )
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            _log.info("create_all_done", tables=list(Base.metadata.tables.keys()))
    except Exception as e:
        _log.error("create_all_failed", error=str(e)[:500], exc_info=True)
        raise
    async with engine.begin() as conn:
        # Lightweight local migration for pre-existing databases
        _log.info("db_migrate_start")
        await conn.execute(
            text(
                "ALTER TABLE applications ADD COLUMN IF NOT EXISTS auto_discovered BOOLEAN DEFAULT FALSE"
            )
        )
        await conn.execute(
            text(
                "ALTER TABLE applications ADD COLUMN IF NOT EXISTS duplicate_warning BOOLEAN DEFAULT FALSE"
            )
        )
        await conn.execute(
            text("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS dedup_key VARCHAR(300)")
        )
        await conn.execute(
            text(
                "ALTER TABLE job_scores ADD COLUMN IF NOT EXISTS languages_matched JSON DEFAULT '[]'"
            )
        )
        await conn.execute(
            text(
                "ALTER TABLE job_scores ADD COLUMN IF NOT EXISTS language_pass BOOLEAN DEFAULT FALSE"
            )
        )
        await conn.execute(
            text(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_scrape_trigger_at TIMESTAMP"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS invite_codes (id UUID PRIMARY KEY DEFAULT gen_random_uuid(), code VARCHAR(32) UNIQUE NOT NULL, created_by UUID REFERENCES users(id) ON DELETE SET NULL, max_uses INTEGER NOT NULL DEFAULT 1, uses INTEGER NOT NULL DEFAULT 0, expires_at TIMESTAMP, created_at TIMESTAMP NOT NULL DEFAULT NOW())"
            )
        )
        await conn.execute(
            text(
                "ALTER TABLE job_scores ADD COLUMN IF NOT EXISTS languages_matched JSON DEFAULT '[]'"
            )
        )
        await conn.execute(
            text(
                "ALTER TABLE job_scores ADD COLUMN IF NOT EXISTS language_pass BOOLEAN DEFAULT FALSE"
            )
        )
        await conn.execute(
            text(
                "ALTER TABLE applications ADD COLUMN IF NOT EXISTS auto_discovered BOOLEAN DEFAULT FALSE"
            )
        )
        for label in ("running", "RUNNING"):
            try:
                await conn.execute(
                    text(f"ALTER TYPE scraperstatus ADD VALUE '{label}'")
                )
            except Exception:
                pass  # value already exists
        _log.info("db_migrate_done")


async def ensure_bootstrap_admin() -> None:
    """Create the configured local admin once without resetting existing data."""
    from sqlalchemy import select
    from app.database.models import User
    from app import constants as C
    from app.utils.security import hash_password

    email = (settings.ADMIN_EMAIL or "").strip().lower()
    password = settings.ADMIN_PASSWORD
    if not email or not password:
        return

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()
        if user:
            changed = False
            if not user.is_admin:
                user.is_admin = True
                changed = True
            if not user.is_active:
                user.is_active = True
                changed = True
            if changed:
                await db.commit()
            return

        db.add(User(
            email=email,
            name=settings.ADMIN_NAME,
            password_hash=hash_password(password),
            is_admin=True,
            is_active=True,
            preferences={
                "locations": [], "roles": [], "salary_min": None,
                "salary_max": None, "score_threshold": C.DEFAULT_SCORE_THRESHOLD,
                "keywords": [], "excluded_keywords": [], "remote_only": False,
            },
            skills=[],
        ))
        await db.commit()
        _log.info("bootstrap_admin_created", email=email)


async def close_db() -> None:
    await engine.dispose()
