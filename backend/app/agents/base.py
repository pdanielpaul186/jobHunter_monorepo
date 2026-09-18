import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, Optional
import structlog

from app.utils.time import utcnow

from app.utils.retry import with_overload_retry
from app import constants as C

logger = structlog.get_logger()


@dataclass
class Task:
    payload: Dict[str, Any]
    user_id: Optional[str] = None
    retries: int = 0


@dataclass
class Result:
    success: bool
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    frozen_until: Optional[datetime] = None


class CircuitBreaker:
    def __init__(
        self,
        name: str,
        failure_threshold: int = C.CB_FAILURE_THRESHOLD,
        recovery_timeout: int = C.CB_RECOVERY_SECONDS,
    ):
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.failures = 0
        self.last_failure: Optional[datetime] = None
        self.state = "closed"

    def can_proceed(self) -> bool:
        if self.state == "closed":
            return True
        if (
            self.last_failure
            and (utcnow() - self.last_failure).total_seconds()
            > self.recovery_timeout
        ):
            self.state = "half-open"
            return True
        return False

    def record_success(self):
        self.failures = 0
        self.state = "closed"

    def record_failure(self):
        self.failures += 1
        self.last_failure = utcnow()
        if self.failures >= self.failure_threshold:
            self.state = "open"
            logger.warning(
                "agent_frozen",
                agent=self.name,
                until=self.last_failure + timedelta(seconds=self.recovery_timeout),
            )

    def frozen_until(self) -> Optional[datetime]:
        if self.state == "open" and self.last_failure:
            return self.last_failure + timedelta(seconds=self.recovery_timeout)
        return None


class BaseAgent(ABC):
    def __init__(
        self,
        name: str,
        model: str,
        failure_threshold: int = C.CB_FAILURE_THRESHOLD,
        freeze_seconds: int = C.CB_RECOVERY_SECONDS,
    ):
        self.name = name
        self.model = model
        self.circuit_breaker = CircuitBreaker(name, failure_threshold, freeze_seconds)

    async def execute(self, task: Task) -> Result:
        if not self.circuit_breaker.can_proceed():
            return Result(
                success=False,
                error=f"{self.name} frozen",
                frozen_until=self.circuit_breaker.frozen_until(),
            )
        try:
            data = await self._run_with_retry(task)
            self.circuit_breaker.record_success()
            return Result(success=True, data=data)
        except Exception as e:
            logger.error("agent_failed", agent=self.name, error=str(e))
            self.circuit_breaker.record_failure()
            return Result(
                success=False,
                error=str(e),
                frozen_until=self.circuit_breaker.frozen_until(),
            )

    @with_overload_retry(operation="agent_run")
    async def _run_with_retry(self, task: Task) -> Dict[str, Any]:
        return await self._run(task)

    @abstractmethod
    async def _run(self, task: Task) -> Dict[str, Any]:
        raise NotImplementedError

    async def _fallback(self, task: Task) -> Dict[str, Any]:
        return {"fallback": True, "task": task.payload}
