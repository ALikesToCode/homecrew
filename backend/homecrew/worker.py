"""Celery app and tasks. Run with:

celery -A homecrew.worker worker --loglevel=INFO
celery -A homecrew.worker beat --loglevel=INFO --schedule /tmp/celerybeat-schedule
"""

from __future__ import annotations

from datetime import UTC, datetime
from functools import cache

from celery import Celery
from sqlalchemy.orm import Session, sessionmaker

from homecrew.config import get_settings
from homecrew.db import make_engine, make_session_factory
from homecrew.logs import configure_logging
from homecrew.reports import export_bookings_csv, send_booking_reminders

settings = get_settings()
configure_logging(settings.log_level, settings.log_format)

celery_app = Celery("homecrew", broker=settings.redis_url or "memory://")
celery_app.conf.update(
    task_always_eager=settings.celery_task_always_eager,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    # Task logs are already JSON lines on stdout; do not re-wrap them as warnings.
    worker_redirect_stdouts=False,
    timezone="UTC",
    beat_schedule={
        "booking-reminders": {
            "task": "homecrew.send_reminders",
            "schedule": float(settings.reminder_interval_seconds),
        }
    },
)


@cache
def _sessions() -> sessionmaker[Session]:
    return make_session_factory(make_engine(settings.database_url))


@celery_app.task(name="homecrew.send_reminders")  # type: ignore[untyped-decorator]
def send_reminders() -> int:
    with _sessions()() as db:
        return send_booking_reminders(db, settings, datetime.now(UTC))


@celery_app.task(name="homecrew.export_bookings")  # type: ignore[untyped-decorator]
def export_bookings(export_id: int) -> str:
    with _sessions()() as db:
        return export_bookings_csv(db, settings, export_id).status.value
