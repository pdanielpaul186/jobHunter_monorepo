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
from app.schemas import (
    UserRegister,
    UserLogin,
    Token,
    TokenRefresh,
    UserProfile,
    InviteCodeCreate,
    InviteCodeResponse,
)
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
    from app.utils.time import utcnow_naive as _utcnow
    from sqlalchemy import select, func
    from app.utils.security import hash_password
    from app.database.models import InviteCode

    result = await db.execute(select(User).where(User.email == user_data.email))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Email already registered")

    mode = settings.REGISTRATION_MODE.lower()
    total = await db.scalar(select(func.count()).select_from(User)) or 0

    if total == 0:
        pass
    elif mode == "open":
        pass
    elif mode == "invite":
        if admin:
            pass
        else:
            code_str = (user_data.invite_code or "").strip()
            if not code_str:
                raise HTTPException(status_code=403, detail="Invite code required")
            invite = (
                await db.execute(select(InviteCode).where(InviteCode.code == code_str))
            ).scalar_one_or_none()
            if not invite:
                raise HTTPException(status_code=403, detail="Invalid invite code")
            if invite.expires_at and invite.expires_at < _utcnow():
                raise HTTPException(status_code=403, detail="Invite code expired")
            if invite.uses >= invite.max_uses:
                raise HTTPException(status_code=403, detail="Invite code already used")
            invite.uses += 1
    elif mode == "closed":
        if not admin:
            raise HTTPException(status_code=403, detail="Registration closed")
    else:
        if not admin:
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


@router.post("/invite", response_model=InviteCodeResponse)
async def create_invite(
    data: InviteCodeCreate,
    admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    import secrets as _secrets
    from datetime import timedelta
    from app.database.models import InviteCode
    from app.utils.time import utcnow_naive as _utcnow

    code = data.code or _secrets.token_urlsafe(8)[:12]
    expires_at = None
    if data.expires_in_days:
        expires_at = _utcnow() + timedelta(days=data.expires_in_days)
    invite = InviteCode(
        code=code,
        created_by=admin.id,
        max_uses=data.max_uses,
        expires_at=expires_at,
    )
    db.add(invite)
    await db.commit()
    await db.refresh(invite)
    return invite


@router.get("/invites", response_model=list[InviteCodeResponse])
async def list_invites(
    admin: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import select
    from app.database.models import InviteCode

    result = await db.execute(select(InviteCode).order_by(InviteCode.created_at.desc()))
    return result.scalars().all()


@router.get("/me", response_model=UserProfile)
async def me(current_user: User = Depends(get_current_user)):
    return current_user
