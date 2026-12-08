"""Test setup. Tests run against a real Postgres (the double-booking guard is a Postgres
exclusion constraint), whose schema is built by the Alembic migrations.

Point TEST_DATABASE_URL at an empty database you can drop tables in.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from datetime import datetime, time
from pathlib import Path

import pytest
from pydantic import SecretStr

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://homecrew:homecrew@localhost:5432/homecrew_test"
)
os.environ.update(
    {
        "DATABASE_URL": TEST_DATABASE_URL,
        "JWT_SECRET": "test-only-secret-not-used-anywhere-else",  # pragma: allowlist secret
        "ENVIRONMENT": "test",
        "LOG_FORMAT": "console",
        "LOG_LEVEL": "WARNING",
    }
)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import Engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from homecrew.config import Settings  # noqa: E402
from homecrew.db import Base, make_session_factory  # noqa: E402
from homecrew.main import create_app  # noqa: E402
from homecrew.models import (  # noqa: E402
    AvailabilityWindow,
    ProfessionalProfile,
    ProfessionalService,
    Role,
    Service,
    User,
    VerificationStatus,
)
from homecrew.reports import export_bookings_csv  # noqa: E402
from homecrew.security import create_access_token, hash_password  # noqa: E402
from tests.helpers import PASSWORD, Actor, next_weekday_local  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    eng = create_engine(TEST_DATABASE_URL)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["database_url"] = TEST_DATABASE_URL
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def password_hash() -> str:
    return hash_password(PASSWORD)


@pytest.fixture(autouse=True)
def _clean_tables(engine: Engine) -> Iterator[None]:
    yield
    names = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        environment="test",
        database_url=TEST_DATABASE_URL,
        jwt_secret=SecretStr("test-only-secret-not-used-anywhere-else"),  # pragma: allowlist secret
        upload_dir=tmp_path / "uploads",
        export_dir=tmp_path / "exports",
        frontend_url="http://frontend.test",
        cors_origins=["http://frontend.test"],
        auth_rate_limit="5/minute",
        log_format="console",
        log_level="WARNING",
    )


@pytest.fixture
def sessions(engine: Engine) -> sessionmaker[Session]:
    return make_session_factory(engine)


@pytest.fixture
def db(sessions: sessionmaker[Session]) -> Iterator[Session]:
    with sessions() as session:
        yield session


class InlineTaskQueue:
    """Runs background jobs synchronously, the way a worker would, with its own session."""

    def __init__(self, sessions: sessionmaker[Session], settings: Settings) -> None:
        self.sessions = sessions
        self.settings = settings

    def export_bookings(self, export_id: int) -> None:
        with self.sessions() as db:
            export_bookings_csv(db, self.settings, export_id)


@pytest.fixture
def app(settings: Settings, sessions: sessionmaker[Session]) -> FastAPI:
    application = create_app(settings)
    application.state.task_queue = InlineTaskQueue(sessions, settings)
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


# --- data helpers -------------------------------------------------------------


@pytest.fixture
def make_user(db: Session, settings: Settings, password_hash: str) -> Callable[..., Actor]:
    counter = {"n": 0}

    def factory(
        role: Role = Role.CUSTOMER,
        *,
        name: str | None = None,
        city: str | None = "Kochi",
        verified: bool = True,
    ) -> Actor:
        counter["n"] += 1
        n = counter["n"]
        user = User(
            email=f"{role.value}{n}@example.com",
            password_hash=password_hash,
            full_name=name or f"Test {role.value.title()} {n}",
            phone=f"+91 90000 0000{n % 10}",
            city=city,
            role=role,
        )
        db.add(user)
        db.flush()
        if role == Role.PROFESSIONAL:
            db.add(
                ProfessionalProfile(
                    user_id=user.id,
                    bio="Ten years of fixing things.",
                    experience_years=10,
                    verification_status=(
                        VerificationStatus.VERIFIED if verified else VerificationStatus.PENDING
                    ),
                )
            )
        db.commit()
        token = create_access_token(user.id, role.value, settings.jwt_secret.get_secret_value(), 60)
        return Actor(user, token)

    return factory


@pytest.fixture
def make_service(db: Session) -> Callable[..., Service]:
    counter = {"n": 0}

    def factory(
        name: str | None = None, category: str = "Plumbing", duration: int = 60, price: int = 50000
    ) -> Service:
        counter["n"] += 1
        service = Service(
            name=name or f"Service {counter['n']}",
            category=category,
            description="Fix leaks and fit taps",
            base_price_minor=price,
            duration_minutes=duration,
        )
        db.add(service)
        db.commit()
        return service

    return factory


@pytest.fixture
def setup_offer(
    db: Session, make_user: Callable[..., Actor], make_service: Callable[..., Service]
) -> Callable[..., tuple[Actor, Service, datetime]]:
    """A verified professional offering one service, available 09:00-17:00 every day.
    Returns the professional, the service and a free slot start (10:00 local, two days out)."""

    def factory(
        professional: Actor | None = None, service: Service | None = None, price: int = 60000
    ) -> tuple[Actor, Service, datetime]:
        pro = professional or make_user(Role.PROFESSIONAL)
        svc = service or make_service()
        db.add(ProfessionalService(professional_id=pro.id, service_id=svc.id, price_minor=price))
        for weekday in range(7):
            db.add(
                AvailabilityWindow(
                    professional_id=pro.id,
                    weekday=weekday,
                    start_time=time(9),
                    end_time=time(17),
                )
            )
        db.commit()
        start = next_weekday_local().replace(hour=10)
        return pro, svc, start

    return factory
