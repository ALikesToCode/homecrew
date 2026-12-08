"""In-app notifications. Each one is also written to the log."""

from __future__ import annotations

import structlog
from sqlalchemy.orm import Session

from homecrew.models import Notification

log = structlog.get_logger(__name__)


def notify(
    db: Session, user_id: int, kind: str, message: str, booking_id: int | None = None
) -> None:
    db.add(Notification(user_id=user_id, kind=kind, message=message, booking_id=booking_id))
    log.info("notification.created", user_id=user_id, kind=kind, booking_id=booking_id)
