"""Bookings: create, list, move through the state machine, pay and review."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from homecrew.bookings import booking_out, create_booking, transition, visible_booking
from homecrew.deps import CurrentUser, CustomerUser, DbDep, PageDep, SettingsDep
from homecrew.errors import ERROR_RESPONSES, conflict, forbidden
from homecrew.models import Booking, BookingStatus, Review, Role
from homecrew.notify import notify
from homecrew.schemas import BookingCreate, BookingOut, Page, ReviewIn, ReviewOut, TransitionIn

router = APIRouter(prefix="/bookings", tags=["bookings"], responses=ERROR_RESPONSES)


@router.post("", status_code=201, summary="Book a professional for a free slot")
def book(
    data: BookingCreate, db: DbDep, settings: SettingsDep, customer: CustomerUser
) -> BookingOut:
    booking = create_booking(db, settings, customer, data, datetime.now(UTC))
    return booking_out(booking, customer, settings)


@router.get("", summary="Your bookings (all bookings for admins), soonest first")
def list_bookings(
    db: DbDep,
    settings: SettingsDep,
    user: CurrentUser,
    paging: PageDep,
    status: Annotated[list[BookingStatus] | None, Query()] = None,
) -> Page[BookingOut]:
    query = select(Booking)
    if user.role == Role.CUSTOMER:
        query = query.where(Booking.customer_id == user.id)
    elif user.role == Role.PROFESSIONAL:
        query = query.where(Booking.professional_id == user.id)
    if status:
        query = query.where(Booking.status.in_(status))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.options(
            selectinload(Booking.service),
            selectinload(Booking.customer),
            selectinload(Booking.professional),
            selectinload(Booking.payment),
            selectinload(Booking.review),
        )
        .order_by(Booking.starts_at.desc(), Booking.id.desc())
        .offset(paging.offset)
        .limit(paging.page_size)
    ).all()
    return Page(
        items=[booking_out(b, user, settings) for b in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.get("/{booking_id}", summary="One booking")
def get_booking(booking_id: int, db: DbDep, settings: SettingsDep, user: CurrentUser) -> BookingOut:
    return booking_out(visible_booking(db, user, booking_id), user, settings)


@router.post(
    "/{booking_id}/transitions",
    summary="Accept, reject, cancel or complete a booking",
    description=(
        "Allowed moves: requested→accepted|rejected|cancelled, accepted→completed|cancelled. "
        "The professional accepts, rejects and completes; the customer cancels. "
        "Anything else returns 409 `illegal_transition`."
    ),
)
def move_booking(
    booking_id: int,
    data: TransitionIn,
    db: DbDep,
    settings: SettingsDep,
    user: CurrentUser,
) -> BookingOut:
    booking = transition(db, settings, user, booking_id, data.action, data.reason)
    return booking_out(booking, user, settings)


@router.post("/{booking_id}/review", status_code=201, summary="Review a completed booking")
def review_booking(booking_id: int, data: ReviewIn, db: DbDep, customer: CustomerUser) -> ReviewOut:
    booking = visible_booking(db, customer, booking_id)
    if booking.customer_id != customer.id:
        raise forbidden("Only the customer can review this booking")
    if booking.status != BookingStatus.COMPLETED:
        raise conflict("not_completed", "You can review a booking once it is completed")
    if booking.review is not None:
        raise conflict("already_reviewed", "This booking already has a review")
    review = Review(
        booking_id=booking.id,
        customer_id=customer.id,
        professional_id=booking.professional_id,
        rating=data.rating,
        comment=data.comment,
    )
    db.add(review)
    notify(
        db,
        booking.professional_id,
        "review_received",
        f"{customer.full_name.split(' ')[0]} rated booking #{booking.id} {data.rating}/5",
        booking.id,
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("already_reviewed", "This booking already has a review") from exc
    return ReviewOut(
        id=review.id,
        booking_id=booking.id,
        rating=review.rating,
        comment=review.comment,
        customer_name=customer.full_name.split(" ")[0],
        service_name=booking.service.name,
        created_at=review.created_at,
    )
