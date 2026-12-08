from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter
from sqlalchemy import func, select, update

from homecrew.deps import CurrentUser, DbDep, PageDep
from homecrew.errors import ERROR_RESPONSES, not_found
from homecrew.models import Notification
from homecrew.schemas import NotificationOut, Page

router = APIRouter(prefix="/notifications", tags=["notifications"], responses=ERROR_RESPONSES)


@router.get("", summary="Your notifications, newest first")
def list_notifications(
    db: DbDep, user: CurrentUser, paging: PageDep, unread_only: bool = False
) -> Page[NotificationOut]:
    query = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Notification.created_at.desc(), Notification.id.desc())
        .offset(paging.offset)
        .limit(paging.page_size)
    ).all()
    return Page(
        items=[NotificationOut.model_validate(n) for n in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.post("/{notification_id}/read", summary="Mark one notification read")
def mark_read(notification_id: int, db: DbDep, user: CurrentUser) -> NotificationOut:
    note = db.get(Notification, notification_id)
    if note is None or note.user_id != user.id:
        raise not_found("Notification")
    if note.read_at is None:
        note.read_at = datetime.now(UTC)
        db.commit()
    return NotificationOut.model_validate(note)


@router.post("/read-all", summary="Mark every notification read")
def mark_all_read(db: DbDep, user: CurrentUser) -> dict[str, int]:
    result = db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    )
    db.commit()
    return {"updated": result.rowcount}  # type: ignore[attr-defined]
