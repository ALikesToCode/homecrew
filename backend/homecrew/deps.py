"""FastAPI dependencies: settings, database session, current user and role checks."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from homecrew.config import Settings
from homecrew.errors import AppError, forbidden
from homecrew.models import Role, User
from homecrew.security import decode_access_token

_bearer = HTTPBearer(auto_error=False)


def get_settings_dep(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_db(request: Request) -> Iterator[Session]:
    session: Session = request.app.state.session_factory()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
DbDep = Annotated[Session, Depends(get_db)]


def get_current_user(
    db: DbDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    unauthorized = AppError(
        401,
        "not_authenticated",
        "Sign in to continue",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    claims = decode_access_token(credentials.credentials, settings.jwt_secret.get_secret_value())
    if claims is None:
        raise unauthorized
    # Load the user on every request so blocking or a role change takes effect at once.
    user = db.get(User, claims.user_id)
    if user is None:
        raise unauthorized
    if user.is_blocked:
        raise AppError(403, "account_blocked", "This account has been blocked")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: Role) -> Callable[[User], User]:
    def dependency(user: CurrentUser) -> User:
        if user.role not in roles:
            raise forbidden(f"This action needs the {' or '.join(r.value for r in roles)} role")
        return user

    return dependency


CustomerUser = Annotated[User, Depends(require_roles(Role.CUSTOMER))]
ProfessionalUser = Annotated[User, Depends(require_roles(Role.PROFESSIONAL))]
AdminUser = Annotated[User, Depends(require_roles(Role.ADMIN))]


class PageParams:
    def __init__(
        self,
        page: Annotated[int, Query(ge=1, le=10_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> None:
        self.page = page
        self.page_size = page_size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


PageDep = Annotated[PageParams, Depends()]
