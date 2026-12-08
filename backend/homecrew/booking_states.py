"""The booking state machine.

    requested --accept--> accepted --complete--> completed
        |                    |
        |--reject--> rejected
        |--cancel--> cancelled <--cancel--|

Every allowed move is listed in ``TRANSITIONS``; anything else is illegal.
``ACTORS`` says which side of the booking may take each action.
"""

from __future__ import annotations

import enum

from homecrew.models import BookingStatus, Role


class BookingAction(enum.StrEnum):
    ACCEPT = "accept"
    REJECT = "reject"
    CANCEL = "cancel"
    COMPLETE = "complete"


TRANSITIONS: dict[tuple[BookingStatus, BookingAction], BookingStatus] = {
    (BookingStatus.REQUESTED, BookingAction.ACCEPT): BookingStatus.ACCEPTED,
    (BookingStatus.REQUESTED, BookingAction.REJECT): BookingStatus.REJECTED,
    (BookingStatus.REQUESTED, BookingAction.CANCEL): BookingStatus.CANCELLED,
    (BookingStatus.ACCEPTED, BookingAction.CANCEL): BookingStatus.CANCELLED,
    (BookingStatus.ACCEPTED, BookingAction.COMPLETE): BookingStatus.COMPLETED,
}

ACTORS: dict[BookingAction, Role] = {
    BookingAction.ACCEPT: Role.PROFESSIONAL,
    BookingAction.REJECT: Role.PROFESSIONAL,
    BookingAction.CANCEL: Role.CUSTOMER,
    BookingAction.COMPLETE: Role.PROFESSIONAL,
}

# Bookings in these states hold the professional's time. The database's
# exclusion constraint uses the same list.
ACTIVE_STATUSES: frozenset[BookingStatus] = frozenset(
    {BookingStatus.REQUESTED, BookingStatus.ACCEPTED, BookingStatus.COMPLETED}
)

TERMINAL_STATUSES: frozenset[BookingStatus] = frozenset(
    {BookingStatus.REJECTED, BookingStatus.CANCELLED, BookingStatus.COMPLETED}
)


class IllegalTransition(Exception):
    def __init__(self, status: BookingStatus, action: BookingAction) -> None:
        super().__init__(f"Cannot {action.value} a booking that is {status.value}")
        self.status = status
        self.action = action


def next_status(status: BookingStatus, action: BookingAction) -> BookingStatus:
    try:
        return TRANSITIONS[(status, action)]
    except KeyError:
        raise IllegalTransition(status, action) from None


def allowed_actions(status: BookingStatus, role: Role) -> list[BookingAction]:
    return [
        action
        for (from_status, action) in TRANSITIONS
        if from_status == status and ACTORS[action] == role
    ]
