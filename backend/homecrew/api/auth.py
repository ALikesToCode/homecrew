from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from homecrew.deps import CurrentUser, DbDep, SettingsDep
from homecrew.errors import ERROR_RESPONSES, AppError, conflict
from homecrew.models import ProfessionalProfile, Role, User
from homecrew.ratelimit import rate_limited
from homecrew.schemas import LoginIn, RegisterIn, TokenOut, UserOut
from homecrew.security import create_access_token, hash_password, needs_rehash, verify_password

router = APIRouter(prefix="/auth", tags=["auth"], responses=ERROR_RESPONSES)


def _token(user: User, settings: SettingsDep) -> TokenOut:
    token = create_access_token(
        user.id, user.role.value, settings.jwt_secret.get_secret_value(), settings.jwt_ttl_minutes
    )
    return TokenOut(
        access_token=token,
        expires_in=settings.jwt_ttl_minutes * 60,
        user=UserOut.model_validate(user),
    )


@router.post(
    "/register",
    status_code=201,
    dependencies=[Depends(rate_limited("register"))],
    summary="Create a customer or professional account",
)
def register(data: RegisterIn, db: DbDep, settings: SettingsDep) -> TokenOut:
    if db.execute(select(User.id).where(User.email == data.email)).first():
        raise conflict("email_taken", "An account with this e-mail already exists")
    user = User(
        email=data.email,
        password_hash=hash_password(data.password),
        full_name=data.full_name,
        phone=data.phone,
        city=data.city,
        role=data.role,
    )
    db.add(user)
    try:
        db.flush()
        if user.role == Role.PROFESSIONAL:
            db.add(ProfessionalProfile(user_id=user.id))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("email_taken", "An account with this e-mail already exists") from exc
    return _token(user, settings)


@router.post(
    "/login",
    dependencies=[Depends(rate_limited("login"))],
    summary="Exchange e-mail and password for an access token",
)
def login(data: LoginIn, db: DbDep, settings: SettingsDep) -> TokenOut:
    user = db.execute(select(User).where(User.email == data.email)).scalar_one_or_none()
    if not verify_password(user.password_hash if user else None, data.password) or user is None:
        raise AppError(401, "invalid_credentials", "E-mail or password is incorrect")
    if user.is_blocked:
        raise AppError(403, "account_blocked", "This account has been blocked")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(data.password)
        db.commit()
    return _token(user, settings)


@router.get("/me", summary="The signed-in user")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
