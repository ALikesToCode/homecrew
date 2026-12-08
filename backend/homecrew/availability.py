"""Turn weekly availability windows into bookable slots for one day."""

from __future__ import annotations

import itertools
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Slot:
    starts_at: datetime
    ends_at: datetime


def day_slots(
    *,
    day: date,
    windows: Iterable[tuple[time, time]],
    duration: timedelta,
    step: timedelta,
    tz: ZoneInfo,
    busy: Iterable[tuple[datetime, datetime]],
    earliest: datetime,
) -> list[Slot]:
    """Every start on ``day`` (a step apart) where a job of ``duration`` fits inside a window,
    starts no earlier than ``earliest`` and overlaps none of the ``busy`` intervals."""
    busy_list = list(busy)
    slots: list[Slot] = []
    for window_start, window_end in sorted(windows):
        start = datetime.combine(day, window_start, tz)
        close = datetime.combine(day, window_end, tz)
        while start + duration <= close:
            end = start + duration
            free = all(end <= b_start or start >= b_end for b_start, b_end in busy_list)
            if start >= earliest and free:
                slots.append(Slot(start, end))
            start += step
    return slots


def windows_overlap(windows: list[tuple[int, time, time]]) -> bool:
    """True if two windows on the same weekday overlap."""
    ordered = sorted(windows)
    return any(prev[0] == cur[0] and cur[1] < prev[2] for prev, cur in itertools.pairwise(ordered))
