import asyncio
import functools
from typing import Callable, TypeVar, Optional
import httpx
import structlog

from app import constants as C

logger = structlog.get_logger()
T = TypeVar("T")

RETRYABLE_STATUS = {502, 503, 504, 429}
RETRYABLE_PHRASES = (
    "temporarily overloaded",
    "overloaded",
    "try again",
    "service unavailable",
    "bad gateway",
)


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        if exc.response.status_code in RETRYABLE_STATUS:
            return True
        try:
            body = exc.response.text.lower()
            return any(p in body for p in RETRYABLE_PHRASES)
        except Exception:
            return False
    if isinstance(
        exc,
        (
            httpx.ConnectError,
            httpx.ReadTimeout,
            httpx.WriteTimeout,
            httpx.PoolTimeout,
            ConnectionError,
            TimeoutError,
            asyncio.TimeoutError,
        ),
    ):
        return True
    msg = str(exc).lower()
    if "502" in msg or "503" in msg or "504" in msg:
        return True
    return any(p in msg for p in RETRYABLE_PHRASES)


def with_overload_retry(
    max_retries: int = C.OVERLOAD_MAX_RETRIES,
    wait_seconds: int = C.OVERLOAD_WAIT_SECONDS,
    operation: str = "operation",
):
    def decorator(fn: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(fn)
        async def async_wrapper(*args, **kwargs) -> T:
            last_exc: Optional[BaseException] = None
            for attempt in range(1, max_retries + 1):
                try:
                    return await fn(*args, **kwargs)
                except Exception as exc:
                    last_exc = exc
                    if not _is_retryable(exc) or attempt == max_retries:
                        raise
                    logger.warning(
                        "overload_retry",
                        operation=operation,
                        attempt=attempt,
                        max_retries=max_retries,
                        error=str(exc),
                        wait_seconds=wait_seconds,
                    )
                    await asyncio.sleep(wait_seconds)
            raise last_exc

        @functools.wraps(fn)
        def sync_wrapper(*args, **kwargs) -> T:
            import time

            last_exc: Optional[BaseException] = None
            for attempt in range(1, max_retries + 1):
                try:
                    return fn(*args, **kwargs)
                except Exception as exc:
                    last_exc = exc
                    if not _is_retryable(exc) or attempt == max_retries:
                        raise
                    logger.warning(
                        "overload_retry",
                        operation=operation,
                        attempt=attempt,
                        max_retries=max_retries,
                        error=str(exc),
                        wait_seconds=wait_seconds,
                    )
                    time.sleep(wait_seconds)
            raise last_exc

        if asyncio.iscoroutinefunction(fn):
            return async_wrapper
        return sync_wrapper

    return decorator
