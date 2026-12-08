"""Plain helpers shared by the tests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from homecrew.models import Service, User

TZ = ZoneInfo("Asia/Kolkata")
PASSWORD = "correct-horse-battery"  # pragma: allowlist secret


@dataclass
class Actor:
    user: User
    token: str

    @property
    def id(self) -> int:
        return self.user.id

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}


def next_weekday_local(days_ahead: int = 2) -> datetime:
    """Midnight, business time zone, a few days from now."""
    day = (datetime.now(TZ) + timedelta(days=days_ahead)).date()
    return datetime.combine(day, time(0), TZ)


def booking_payload(pro: Actor, service: Service, start: datetime) -> dict[str, object]:
    return {
        "professional_id": pro.id,
        "service_id": service.id,
        "starts_at": start.astimezone(UTC).isoformat(),
        "address": "12 Test Lane, Kochi",
        "notes": "Kitchen sink",
    }


def utcnow() -> datetime:
    return datetime.now(UTC)
