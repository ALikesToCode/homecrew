"""The state machine on its own: every (state, action) pair is either listed or illegal."""

from __future__ import annotations

import itertools

import pytest

from homecrew.booking_states import (
    ACTIVE_STATUSES,
    TERMINAL_STATUSES,
    TRANSITIONS,
    BookingAction,
    IllegalTransition,
    allowed_actions,
    next_status,
)
from homecrew.models import BookingStatus, Role

EXPECTED = {
    (BookingStatus.REQUESTED, BookingAction.ACCEPT): BookingStatus.ACCEPTED,
    (BookingStatus.REQUESTED, BookingAction.REJECT): BookingStatus.REJECTED,
    (BookingStatus.REQUESTED, BookingAction.CANCEL): BookingStatus.CANCELLED,
    (BookingStatus.ACCEPTED, BookingAction.CANCEL): BookingStatus.CANCELLED,
    (BookingStatus.ACCEPTED, BookingAction.COMPLETE): BookingStatus.COMPLETED,
}

ALL_PAIRS = list(itertools.product(BookingStatus, BookingAction))
ILLEGAL = [pair for pair in ALL_PAIRS if pair not in EXPECTED]


def test_transition_table_is_exactly_the_documented_one() -> None:
    assert TRANSITIONS == EXPECTED


@pytest.mark.parametrize(("status", "action"), list(EXPECTED))
def test_allowed_transitions(status: BookingStatus, action: BookingAction) -> None:
    assert next_status(status, action) == EXPECTED[(status, action)]


@pytest.mark.parametrize(("status", "action"), ILLEGAL)
def test_illegal_transitions_raise(status: BookingStatus, action: BookingAction) -> None:
    with pytest.raises(IllegalTransition):
        next_status(status, action)


@pytest.mark.parametrize("status", sorted(TERMINAL_STATUSES))
def test_terminal_states_have_no_way_out(status: BookingStatus) -> None:
    for action in BookingAction:
        with pytest.raises(IllegalTransition):
            next_status(status, action)


def test_allowed_actions_by_role() -> None:
    assert allowed_actions(BookingStatus.REQUESTED, Role.PROFESSIONAL) == [
        BookingAction.ACCEPT,
        BookingAction.REJECT,
    ]
    assert allowed_actions(BookingStatus.REQUESTED, Role.CUSTOMER) == [BookingAction.CANCEL]
    assert allowed_actions(BookingStatus.ACCEPTED, Role.PROFESSIONAL) == [BookingAction.COMPLETE]
    assert allowed_actions(BookingStatus.COMPLETED, Role.CUSTOMER) == []
    assert allowed_actions(BookingStatus.REQUESTED, Role.ADMIN) == []


def test_rejected_and_cancelled_bookings_free_the_slot() -> None:
    assert BookingStatus.REJECTED not in ACTIVE_STATUSES
    assert BookingStatus.CANCELLED not in ACTIVE_STATUSES
    assert {BookingStatus.REQUESTED, BookingStatus.ACCEPTED} <= ACTIVE_STATUSES
