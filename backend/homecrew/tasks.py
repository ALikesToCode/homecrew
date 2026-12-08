"""How the API hands work to the background worker. Swappable so tests can run jobs inline."""

from __future__ import annotations

from typing import Protocol


class TaskQueue(Protocol):
    def export_bookings(self, export_id: int) -> None: ...


class CeleryTaskQueue:
    def export_bookings(self, export_id: int) -> None:
        from homecrew.worker import export_bookings

        export_bookings.delay(export_id)
