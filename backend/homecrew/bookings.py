"""Booking rules: who can book what and when, and how a booking moves between states."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from psycopg import errors as pg_errors
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from homecrew.availability import Slot, day_slots
from homecrew.booking_states import (
    ACTIVE_STATUSES,
    ACTORS,
    BookingAction,
    IllegalTransition,
    allowed_actions,
    next_status,
)
from homecrew.config import Settings
from homecrew.errors import AppError, conflict, forbidden, not_found
from homecrew.models import (
    AvailabilityWindow,
    Booking,
    BookingEvent,
    BookingStatus,
    ProfessionalProfile,
    ProfessionalService,
    Role,
    Service,
    User,
    VerificationStatus,
)
from homecrew.notify import notify
from homecrew.schemas import BookingCreate, BookingOut, PartyOut, ServiceOut


def bookable_professional(db: Session, professional_id: int, *, lock: bool = False) -> User:
    query = (
        select(ProfessionalProfile)
        .join(User, User.id == ProfessionalProfile.user_id)
        .where(ProfessionalProfile.user_id == professional_id)
    )
    if lock:
        # Serialises bookings for one professional so concurrent requests queue here
        # instead of racing; the exclusion constraint is still the final guard.
        query = query.with_for_update(of=ProfessionalProfile)
    profile = db.execute(query).scalar_one_or_none()
    if profile is None or profile.user.is_blocked:
        raise not_found("Professional")
    if profile.verification_status != VerificationStatus.VERIFIED:
        raise not_found("Professional")
    return profile.user


def get_offer(db: Session, professional_id: int, service_id: int) -> ProfessionalService:
    offer = db.execute(
        select(ProfessionalService)
        .options(joinedload(ProfessionalService.service))
        .where(
            ProfessionalService.professional_id == professional_id,
            ProfessionalService.service_id == service_id,
        )
    ).scalar_one_or_none()
    if offer is None or not offer.service.is_active:
        raise not_found("Service offer")
    return offer


def available_slots(
    db: Session,
    settings: Settings,
    professional_id: int,
    service: Service,
    day: date,
    now: datetime,
) -> list[Slot]:
    tz = ZoneInfo(settings.timezone)
    earliest = now + timedelta(minutes=settings.booking_lead_minutes)
    if day > (now.astimezone(tz) + timedelta(days=settings.booking_horizon_days)).date():
        return []
    windows = db.execute(
        select(AvailabilityWindow.start_time, AvailabilityWindow.end_time).where(
            AvailabilityWindow.professional_id == professional_id,
            AvailabilityWindow.weekday == day.weekday(),
        )
    ).all()
    day_start = datetime.combine(day, datetime.min.time(), tz)
    busy = db.execute(
        select(Booking.starts_at, Booking.ends_at).where(
            Booking.professional_id == professional_id,
            Booking.status.in_(ACTIVE_STATUSES),
            Booking.ends_at > day_start,
            Booking.starts_at < day_start + timedelta(days=1),
        )
    ).all()
    return day_slots(
        day=day,
        windows=[(w.start_time, w.end_time) for w in windows],
        duration=timedelta(minutes=service.duration_minutes),
        step=timedelta(minutes=settings.slot_step_minutes),
        tz=tz,
        busy=[(b.starts_at, b.ends_at) for b in busy],
        earliest=earliest,
    )


def _is_overlap_violation(exc: IntegrityError) -> bool:
    return isinstance(exc.orig, pg_errors.ExclusionViolation)


def create_booking(
    db: Session, settings: Settings, customer: User, data: BookingCreate, now: datetime
) -> Booking:
    if data.starts_at.tzinfo is None:
        raise AppError(422, "validation_error", "starts_at must include a time zone offset")
    professional = bookable_professional(db, data.professional_id, lock=True)
    offer = get_offer(db, professional.id, data.service_id)
    service = offer.service
    starts_at = data.starts_at.astimezone(UTC)
    local_day = starts_at.astimezone(ZoneInfo(settings.timezone)).date()
    slots = available_slots(db, settings, professional.id, service, local_day, now)
    if not any(slot.starts_at == starts_at for slot in slots):
        raise conflict("slot_unavailable", "That time is no longer available")

    booking = Booking(
        customer_id=customer.id,
        professional_id=professional.id,
        service_id=service.id,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=service.duration_minutes),
        status=BookingStatus.REQUESTED,
        price_minor=offer.price_minor,
        address=data.address,
        notes=data.notes,
    )
    db.add(booking)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if _is_overlap_violation(exc):
            raise conflict("slot_unavailable", "That time is no longer available") from exc
        raise
    db.add(
        BookingEvent(
            booking_id=booking.id,
            actor_id=customer.id,
            from_status=None,
            to_status=BookingStatus.REQUESTED,
        )
    )
    notify(
        db,
        professional.id,
        "booking_requested",
        f"New request: {service.name} on {_local(starts_at, settings)}",
        booking.id,
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _is_overlap_violation(exc):
            raise conflict("slot_unavailable", "That time is no longer available") from exc
        raise
    return booking


def load_booking(db: Session, booking_id: int, *, lock: bool = False) -> Booking | None:
    query = select(Booking).where(Booking.id == booking_id)
    if lock:
        query = query.with_for_update()
    return db.execute(query).scalar_one_or_none()


def visible_booking(db: Session, user: User, booking_id: int, *, lock: bool = False) -> Booking:
    booking = load_booking(db, booking_id, lock=lock)
    if booking is None:
        raise not_found("Booking")
    if user.role == Role.ADMIN or user.id in (booking.customer_id, booking.professional_id):
        return booking
    raise not_found("Booking")


def transition(
    db: Session,
    settings: Settings,
    actor: User,
    booking_id: int,
    action: BookingAction,
    reason: str | None,
) -> Booking:
    booking = visible_booking(db, actor, booking_id, lock=True)
    party_id = booking.customer_id if ACTORS[action] == Role.CUSTOMER else booking.professional_id
    if actor.role != ACTORS[action] or actor.id != party_id:
        raise forbidden(f"Only the {ACTORS[action].value} on this booking can {action.value} it")
    if action in (BookingAction.ACCEPT, BookingAction.COMPLETE):
        profile = db.get(ProfessionalProfile, actor.id)
        if profile is None or profile.verification_status != VerificationStatus.VERIFIED:
            raise forbidden("Your profile must be verified before you take jobs")
    try:
        new_status = next_status(booking.status, action)
    except IllegalTransition as exc:
        raise conflict("illegal_transition", str(exc)) from exc

    old_status = booking.status
    booking.status = new_status
    if action in (BookingAction.REJECT, BookingAction.CANCEL):
        booking.status_reason = reason
    db.add(
        BookingEvent(
            booking_id=booking.id, actor_id=actor.id, from_status=old_status, to_status=new_status
        )
    )
    other = booking.professional_id if actor.id == booking.customer_id else booking.customer_id
    notify(
        db,
        other,
        f"booking_{new_status.value}",
        f"Booking #{booking.id} ({booking.service.name}) is now {new_status.value}",
        booking.id,
    )
    db.commit()
    return booking


def _local(moment: datetime, settings: Settings) -> str:
    return moment.astimezone(ZoneInfo(settings.timezone)).strftime("%d %b %Y, %H:%M")


def booking_out(booking: Booking, viewer: User, settings: Settings) -> BookingOut:
    # Phone numbers are shared between the two parties only once the job is accepted.
    share_contact = booking.status in (BookingStatus.ACCEPTED, BookingStatus.COMPLETED)
    return BookingOut(
        id=booking.id,
        status=booking.status,
        service=ServiceOut.model_validate(booking.service),
        customer=PartyOut(
            id=booking.customer.id,
            full_name=booking.customer.full_name,
            phone=booking.customer.phone if share_contact else None,
        ),
        professional=PartyOut(
            id=booking.professional.id,
            full_name=booking.professional.full_name,
            phone=booking.professional.phone if share_contact else None,
        ),
        starts_at=booking.starts_at,
        ends_at=booking.ends_at,
        price_minor=booking.price_minor,
        currency=settings.currency,
        address=booking.address,
        notes=booking.notes,
        status_reason=booking.status_reason,
        payment_status=booking.payment.status if booking.payment else None,
        review_rating=booking.review.rating if booking.review else None,
        allowed_actions=allowed_actions(booking.status, viewer.role),
        created_at=booking.created_at,
    )
