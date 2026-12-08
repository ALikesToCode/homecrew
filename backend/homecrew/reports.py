"""Background jobs' logic: booking reminders and the admin CSV export.

Kept free of Celery so tests can call it directly; ``homecrew.worker`` wraps it in tasks.
"""

from __future__ import annotations

import csv
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from homecrew.config import Settings
from homecrew.models import Booking, BookingStatus, ExportStatus, ReportExport
from homecrew.notify import notify

log = structlog.get_logger(__name__)

CSV_COLUMNS = [
    "booking_id",
    "created_at",
    "starts_at",
    "status",
    "service",
    "category",
    "customer",
    "professional",
    "price_minor",
    "currency",
    "payment_status",
    "rating",
]


def send_booking_reminders(db: Session, settings: Settings, now: datetime) -> int:
    """Notify both sides of each accepted booking that starts within the lead time, once."""
    due = db.scalars(
        select(Booking)
        .where(
            Booking.status == BookingStatus.ACCEPTED,
            Booking.reminder_sent_at.is_(None),
            Booking.starts_at > now,
            Booking.starts_at <= now + timedelta(hours=settings.reminder_lead_hours),
        )
        .order_by(Booking.starts_at)
        .with_for_update(skip_locked=True)
    ).all()
    tz = ZoneInfo(settings.timezone)
    for booking in due:
        when = booking.starts_at.astimezone(tz).strftime("%d %b, %H:%M")
        message = f"Reminder: {booking.service.name} (booking #{booking.id}) at {when}"
        notify(db, booking.customer_id, "booking_reminder", message, booking.id)
        notify(db, booking.professional_id, "booking_reminder", message, booking.id)
        booking.reminder_sent_at = now
    db.commit()
    log.info("reminders.sent", count=len(due))
    return len(due)


def _cell(value: object) -> str:
    """Stop spreadsheet apps from running cell contents as formulas."""
    text = "" if value is None else str(value)
    if text and text[0] in "=+-@\t\r":
        return "'" + text
    return text


def export_bookings_csv(db: Session, settings: Settings, export_id: int) -> ReportExport:
    export = db.get(ReportExport, export_id)
    if export is None:
        raise LookupError(f"export {export_id} not found")
    if export.status == ExportStatus.READY:
        return export
    export_dir = Path(settings.export_dir)
    export_dir.mkdir(parents=True, exist_ok=True)
    file_name = f"bookings-{export.id}.csv"
    tmp_path = export_dir / f".{file_name}.part"
    try:
        rows = 0
        with tmp_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(CSV_COLUMNS)
            query = (
                select(Booking)
                .options(
                    selectinload(Booking.service),
                    selectinload(Booking.customer),
                    selectinload(Booking.professional),
                    selectinload(Booking.payment),
                    selectinload(Booking.review),
                )
                .order_by(Booking.id)
                .execution_options(yield_per=500)
            )
            for booking in db.scalars(query):
                writer.writerow(
                    [
                        _cell(v)
                        for v in (
                            booking.id,
                            booking.created_at.isoformat(),
                            booking.starts_at.isoformat(),
                            booking.status.value,
                            booking.service.name,
                            booking.service.category,
                            booking.customer.full_name,
                            booking.professional.full_name,
                            booking.price_minor,
                            settings.currency,
                            booking.payment.status.value if booking.payment else "",
                            booking.review.rating if booking.review else "",
                        )
                    ]
                )
                rows += 1
        os.replace(tmp_path, export_dir / file_name)
        export.status = ExportStatus.READY
        export.file_name = file_name
        export.row_count = rows
    except Exception as exc:
        tmp_path.unlink(missing_ok=True)
        export.status = ExportStatus.FAILED
        export.error = str(exc)[:500]
        log.exception("export.failed", export_id=export.id)
    export.finished_at = datetime.now(UTC)
    db.commit()
    log.info("export.finished", export_id=export.id, status=export.status.value)
    return export
