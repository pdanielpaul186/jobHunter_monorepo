from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import get_settings

settings = get_settings()


def _async_url(url: str) -> str:
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    if url.startswith("postgresql+psycopg2://"):
        return url.replace("postgresql+psycopg2://", "postgresql+asyncpg://", 1)
    if url.startswith("postgresql://") and "+asyncpg" not in url:
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


def _sync_url(url: str) -> str:
    u = url.replace("+asyncpg", "")
    if u.startswith("postgres://"):
        return u.replace("postgres://", "postgresql://", 1)
    return u


engine = create_async_engine(
    _async_url(settings.DATABASE_URL),
    pool_size=settings.DB_POOL_SIZE,
    max_overflow=settings.DB_MAX_OVERFLOW,
    pool_pre_ping=True,
    echo=settings.DEBUG,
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

    import structlog as _structlog

    _log = _structlog.get_logger()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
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


async def close_db() -> None:
    await engine.dispose()
