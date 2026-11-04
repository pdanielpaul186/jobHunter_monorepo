from typing import Optional
from uuid import UUID

from fastapi import Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.config import get_settings
from app.database.session import get_db
from app.database.models import User, DismissedJob

settings = get_settings()
security = HTTPBearer(auto_error=False)


class TokenData:
    def __init__(self, user_id: UUID, email: str):
        self.user_id = user_id
        self.email = email


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
        )
        user_id: str = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid token")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")

    result = await db.execute(select(User).where(User.id == UUID(user_id)))
    user = result.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or inactive")

    return user


async def get_current_admin_user(
    current_user: User = Depends(get_current_user),
) -> User:
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin required")
    return current_user


async def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    """Return the authenticated user, or None if no credentials were sent.

    Invalid/expired credentials still raise 401 (unlike get_optional_admin_user,
    which also swallows authenticated non-admins).
    """
    if not credentials:
        return None
    return await get_current_user(credentials, db)


async def get_optional_admin_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    if not credentials:
        return None
    try:
        current_user = await get_current_user(credentials, db)
    except HTTPException:
        return None
    return current_user if current_user.is_admin else None


def create_access_token(user_id: UUID, email: str) -> str:
    from datetime import timedelta

    from app.utils.time import utcnow

    expire = utcnow() + timedelta(
        minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES
    )
    return jwt.encode(
        {"sub": str(user_id), "email": email, "exp": expire, "type": "access"},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )


def create_refresh_token(user_id: UUID, email: str) -> str:
    from datetime import timedelta

    from app.utils.time import utcnow

    expire = utcnow() + timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS)
    return jwt.encode(
        {"sub": str(user_id), "email": email, "exp": expire, "type": "refresh"},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )


def verify_refresh_token(token: str) -> Optional[TokenData]:
    try:
        payload = jwt.decode(
            token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM]
        )
        if payload.get("type") != "refresh":
            return None
        return TokenData(UUID(payload["sub"]), payload["email"])
    except (JWTError, KeyError, ValueError):
        return None


async def assert_not_dismissed(db: AsyncSession, user_id: UUID, job_id: UUID) -> None:
    """Dismissed jobs are invisible everywhere — detail, prep, board included."""
    row = await db.execute(
        select(DismissedJob).where(
            DismissedJob.user_id == user_id, DismissedJob.job_id == job_id
        )
    )
    if row.scalar_one_or_none() is not None:
        raise HTTPException(status_code=404, detail="Job not found")


async def get_user_from_access_token(token: str, db: AsyncSession) -> Optional[User]:
    """Validate a raw access token (for SSE endpoints that can't send headers)."""
    try:
        payload = jwt.decode(
            token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM]
        )
        if payload.get("type") != "access":
            return None
        result = await db.execute(select(User).where(User.id == UUID(payload["sub"])))
        user = result.scalar_one_or_none()
        return user if user and user.is_active else None
    except (JWTError, KeyError, ValueError):
        return None
