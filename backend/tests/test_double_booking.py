"""No professional can hold two overlapping active bookings, even under concurrency.

Two layers are tested separately:
* the database: the ``bookings_no_overlap`` exclusion constraint, with plain SQL;
* the service: ``create_booking`` called from many threads at once.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from psycopg import errors as pg_errors
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from homecrew.bookings import create_booking
from homecrew.config import Settings
from homecrew.errors import AppError
from homecrew.models import Role, Service
from homecrew.schemas import BookingCreate
from tests.helpers import Actor

INSERT = text(
    """
    INSERT INTO bookings (customer_id, professional_id, service_id, starts_at, ends_at,
                          status, price_minor, address)
    VALUES (:customer, :pro, :service, :starts, :ends, :status, 1000, 'somewhere')
    """
)


def _row(
    customer: Actor,
    pro: Actor,
    svc: Service,
    start: datetime,
    hours: float = 1,
    status: str = "requested",
) -> dict[str, object]:
    return {
        "customer": customer.id,
        "pro": pro.id,
        "service": svc.id,
        "starts": start,
        "ends": start + timedelta(hours=hours),
        "status": status,
    }


@pytest.fixture
def parties(
    make_user: Callable[..., Actor],
    setup_offer: Callable[..., tuple[Actor, Service, datetime]],
) -> tuple[Actor, Actor, Service, datetime]:
    pro, svc, start = setup_offer()
    return make_user(Role.CUSTOMER), pro, svc, start


def test_constraint_rejects_overlap_in_plain_sql(
    engine: Engine, parties: tuple[Actor, Actor, Service, datetime]
) -> None:
    customer, pro, svc, start = parties
    with engine.begin() as conn:
        conn.execute(INSERT, _row(customer, pro, svc, start))
    with pytest.raises(IntegrityError) as caught, engine.begin() as conn:
        conn.execute(INSERT, _row(customer, pro, svc, start + timedelta(minutes=59)))
    assert isinstance(caught.value.orig, pg_errors.ExclusionViolation)


def test_constraint_allows_touching_and_inactive_rows(
    engine: Engine,
    parties: tuple[Actor, Actor, Service, datetime],
    make_user: Callable[..., Actor],
) -> None:
    customer, pro, svc, start = parties
    with engine.begin() as conn:
        conn.execute(INSERT, _row(customer, pro, svc, start))
        # Back to back: [10:00, 11:00) and [11:00, 12:00) do not overlap.
        conn.execute(INSERT, _row(customer, pro, svc, start + timedelta(hours=1)))
        # Cancelled and rejected bookings do not hold the time.
        conn.execute(INSERT, _row(customer, pro, svc, start, status="cancelled"))
        conn.execute(INSERT, _row(customer, pro, svc, start, status="rejected"))
        # Another professional at the same time is fine.
        other = make_user(Role.PROFESSIONAL)
        conn.execute(INSERT, _row(customer, other, svc, start))


def test_constraint_holds_under_concurrent_inserts(
    engine: Engine, parties: tuple[Actor, Actor, Service, datetime]
) -> None:
    """Raw inserts racing each other, with no application-level lock at all."""
    customer, pro, svc, start = parties
    workers = 8
    barrier = threading.Barrier(workers)

    def attempt(offset_minutes: int) -> str:
        with engine.connect() as conn:
            barrier.wait()
            try:
                conn.execute(
                    INSERT, _row(customer, pro, svc, start + timedelta(minutes=offset_minutes))
                )
                conn.commit()
                return "ok"
            except DBAPIError as exc:
                conn.rollback()
                return type(exc.orig).__name__

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(attempt, [i * 5 for i in range(workers)]))
    assert results.count("ok") == 1, results
    # Losers fail on the constraint; Postgres may also break a wait cycle as a deadlock.
    assert set(results) - {"ok"} <= {"ExclusionViolation", "DeadlockDetected"}, results


@pytest.mark.parametrize("round_", range(20))
def test_concurrent_bookings_of_one_slot_have_one_winner(
    round_: int,
    sessions: sessionmaker[Session],
    settings: Settings,
    parties: tuple[Actor, Actor, Service, datetime],
    make_user: Callable[..., Actor],
) -> None:
    _, pro, svc, start = parties
    customers = [make_user(Role.CUSTOMER).user for _ in range(6)]
    barrier = threading.Barrier(len(customers))
    now = datetime.now(UTC)

    def attempt(index: int) -> str:
        data = BookingCreate(
            professional_id=pro.id,
            service_id=svc.id,
            # Overlapping but different starts, so the race is about ranges, not equality.
            starts_at=start + timedelta(minutes=30 * (index % 2)),
            address="1 Race Street",
        )
        with sessions() as db:
            customer = db.merge(customers[index])
            barrier.wait()
            try:
                create_booking(db, settings, customer, data, now)
                return "created"
            except AppError as exc:
                return exc.code

    with ThreadPoolExecutor(len(customers)) as pool:
        results = list(pool.map(attempt, range(len(customers))))
    assert results.count("created") == 1, results
    assert set(results) - {"created"} == {"slot_unavailable"}
