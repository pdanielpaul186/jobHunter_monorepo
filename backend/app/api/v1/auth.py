from fastapi import APIRouter, Depends, HTTPException, status, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_current_user,
    get_current_admin_user,
    get_optional_admin_user,
    create_access_token,
    create_refresh_token,
    verify_refresh_token,
)
from app.database.session import get_db
from app.database.models import User
from app.schemas import UserRegister, UserLogin, Token, TokenRefresh, UserProfile
from app.config import get_settings
from app import constants as C

settings = get_settings()
router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register", response_model=UserProfile, status_code=status.HTTP_201_CREATED
)
async def register(
    user_data: UserRegister,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(get_optional_admin_user),
):
    from sqlalchemy import select, func
    from app.utils.security import hash_password

    result = await db.execute(select(User).where(User.email == user_data.email))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Email already registered")

    # Bootstrap: first-ever user becomes admin and needs no token.
    # Afterwards, only admins can register (3-user personal app).
    total = await db.scalar(select(func.count()).select_from(User)) or 0
    if total > 0 and not admin:
        raise HTTPException(status_code=403, detail="Admin required")

    user = User(
        email=user_data.email,
        name=user_data.name,
        password_hash=hash_password(user_data.password),
        is_admin=(total == 0),
        preferences={
            "locations": [],
            "roles": [],
            "salary_min": None,
            "salary_max": None,
            "score_threshold": C.DEFAULT_SCORE_THRESHOLD,
            "keywords": [],
            "excluded_keywords": [],
            "remote_only": False,
        },
        skills=[],
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@router.post("/login", response_model=Token)
async def login(
    credentials: UserLogin, response: Response, db: AsyncSession = Depends(get_db)
):
    from sqlalchemy import select
    from app.utils.security import verify_password

    result = await db.execute(select(User).where(User.email == credentials.email))
    user = result.scalar_one_or_none()

    if not user or not verify_password(credentials.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account deactivated")

    access_token = create_access_token(user.id, user.email)
    refresh_token = create_refresh_token(user.id, user.email)

    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=not settings.DEBUG,
        samesite="lax",
        max_age=60 * 60 * 24 * 7,
    )

    return Token(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/refresh", response_model=Token)
async def refresh_token(
    token_data: TokenRefresh, response: Response, db: AsyncSession = Depends(get_db)
):
    payload = verify_refresh_token(token_data.refresh_token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    result = await db.execute(select(User).where(User.id == payload.user_id))
    user = result.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found")

    access_token = create_access_token(user.id, user.email)
    new_refresh = create_refresh_token(user.id, user.email)

    response.set_cookie(
        key="refresh_token",
        value=new_refresh,
        httponly=True,
        secure=not settings.DEBUG,
        samesite="lax",
        max_age=60 * 60 * 24 * 7,
    )

    return Token(
        access_token=access_token,
        refresh_token=new_refresh,
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie(
        "refresh_token", httponly=True, secure=not settings.DEBUG, samesite="lax"
    )
    return {"detail": "Logged out"}


@router.get("/me", response_model=UserProfile)
async def me(current_user: User = Depends(get_current_user)):
    return current_user
