from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from homecrew.availability import day_slots, windows_overlap

TZ = ZoneInfo("Asia/Kolkata")
DAY = date(2030, 1, 7)  # a Monday
HOUR = timedelta(hours=1)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime.combine(DAY, time(hour, minute), TZ)


def starts(**overrides: object) -> list[tuple[int, int]]:
    args: dict[str, object] = {
        "day": DAY,
        "windows": [(time(9), time(12))],
        "duration": HOUR,
        "step": timedelta(minutes=30),
        "tz": TZ,
        "busy": [],
        "earliest": at(0),
    }
    args.update(overrides)
    slots = day_slots(**args)  # type: ignore[arg-type]
    return [(s.starts_at.hour, s.starts_at.minute) for s in slots]


def test_slots_fit_inside_the_window() -> None:
    assert starts() == [(9, 0), (9, 30), (10, 0), (10, 30), (11, 0)]


def test_busy_interval_removes_overlapping_starts_only() -> None:
    # A booking 10:00-11:00 blocks 9:30, 10:00 and 10:30; 9:00 ends exactly as it starts.
    assert starts(busy=[(at(10), at(11))]) == [(9, 0), (11, 0)]


def test_earliest_cuts_off_the_morning() -> None:
    assert starts(earliest=at(10, 15)) == [(10, 30), (11, 0)]


def test_two_windows_and_a_long_job() -> None:
    windows = [(time(14), time(17)), (time(9), time(11))]
    assert starts(windows=windows, duration=2 * HOUR, step=HOUR) == [(9, 0), (14, 0), (15, 0)]


def test_slots_are_time_zone_aware() -> None:
    slot = day_slots(
        day=DAY,
        windows=[(time(9), time(10))],
        duration=HOUR,
        step=HOUR,
        tz=TZ,
        busy=[],
        earliest=at(0),
    )[0]
    assert slot.starts_at.utcoffset() == timedelta(hours=5, minutes=30)


def test_windows_overlap() -> None:
    assert windows_overlap([(0, time(9), time(12)), (0, time(11), time(13))])
    assert not windows_overlap([(0, time(9), time(12)), (0, time(12), time(13))])
    assert not windows_overlap([(0, time(9), time(12)), (1, time(10), time(11))])
