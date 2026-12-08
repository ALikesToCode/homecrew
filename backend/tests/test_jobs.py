"""Background jobs: reminders run once per booking; the worker wires the schedule."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from homecrew.config import Settings
from homecrew.models import Booking, BookingStatus, Notification, Role, Service
from homecrew.reports import send_booking_reminders
from tests.helpers import Actor


def _booking(
    db: Session, customer: Actor, pro: Actor, svc: Service, start: datetime, status: BookingStatus
) -> Booking:
    booking = Booking(
        customer_id=customer.id,
        professional_id=pro.id,
        service_id=svc.id,
        starts_at=start,
        ends_at=start + timedelta(hours=1),
        status=status,
        price_minor=1000,
        address="1 Reminder Road",
    )
    db.add(booking)
    db.commit()
    return booking


def test_reminders_go_out_once_for_accepted_bookings_starting_soon(
    db: Session,
    settings: Settings,
    make_user: Callable[..., Actor],
    make_service: Callable[..., Service],
) -> None:
    customer, pro, svc = make_user(Role.CUSTOMER), make_user(Role.PROFESSIONAL), make_service()
    now = datetime.now(UTC).replace(microsecond=0)
    soon = _booking(db, customer, pro, svc, now + timedelta(hours=3), BookingStatus.ACCEPTED)
    _booking(db, customer, pro, svc, now + timedelta(hours=5), BookingStatus.REQUESTED)
    _booking(db, customer, pro, svc, now + timedelta(days=3), BookingStatus.ACCEPTED)
    _booking(db, customer, pro, svc, now - timedelta(hours=1), BookingStatus.ACCEPTED)

    assert send_booking_reminders(db, settings, now) == 1
    reminders = db.scalars(
        select(Notification).where(Notification.kind == "booking_reminder")
    ).all()
    assert {n.user_id for n in reminders} == {customer.id, pro.id}
    assert all(n.booking_id == soon.id for n in reminders)

    assert send_booking_reminders(db, settings, now + timedelta(minutes=10)) == 0


def test_worker_registers_tasks_and_schedule() -> None:
    from homecrew.worker import celery_app

    assert "homecrew.send_reminders" in celery_app.tasks
    assert "homecrew.export_bookings" in celery_app.tasks
    schedule = celery_app.conf.beat_schedule["booking-reminders"]
    assert schedule["task"] == "homecrew.send_reminders"
