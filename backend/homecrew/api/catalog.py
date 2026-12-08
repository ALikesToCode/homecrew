"""Public browsing: the service catalogue, professionals, their reviews and free slots."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from homecrew.bookings import available_slots, bookable_professional, get_offer
from homecrew.deps import DbDep, PageDep, SettingsDep
from homecrew.errors import ERROR_RESPONSES, not_found
from homecrew.models import (
    ProfessionalProfile,
    ProfessionalService,
    Review,
    Service,
    User,
    VerificationStatus,
)
from homecrew.schemas import (
    OfferedService,
    Page,
    ProfessionalCard,
    ReviewOut,
    ServiceOut,
    SlotOut,
)

router = APIRouter(tags=["catalogue"], responses=ERROR_RESPONSES)


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/services", summary="Search the active service catalogue")
def list_services(
    db: DbDep,
    paging: PageDep,
    q: Annotated[str | None, Query(max_length=80)] = None,
    category: Annotated[str | None, Query(max_length=60)] = None,
) -> Page[ServiceOut]:
    query = select(Service).where(Service.is_active.is_(True))
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        query = query.where(
            or_(
                Service.name.ilike(pattern, escape="\\"),
                Service.description.ilike(pattern, escape="\\"),
                Service.category.ilike(pattern, escape="\\"),
            )
        )
    if category:
        query = query.where(func.lower(Service.category) == category.strip().lower())
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Service.category, Service.name).offset(paging.offset).limit(paging.page_size)
    ).all()
    return Page(
        items=[ServiceOut.model_validate(s) for s in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.get("/services/categories", summary="Categories that have active services")
def list_categories(db: DbDep) -> list[str]:
    return list(
        db.scalars(
            select(Service.category)
            .where(Service.is_active.is_(True))
            .distinct()
            .order_by(Service.category)
        )
    )


@router.get("/services/{service_id}", summary="One active service")
def get_service(service_id: int, db: DbDep) -> ServiceOut:
    service = db.get(Service, service_id)
    if service is None or not service.is_active:
        raise not_found("Service")
    return ServiceOut.model_validate(service)


def _ratings() -> Select[tuple[int, float, int]]:
    return select(
        Review.professional_id,
        func.avg(Review.rating).label("avg"),
        func.count(Review.id).label("n"),
    ).group_by(Review.professional_id)


def _offers(db: Session, professional_id: int) -> list[OfferedService]:
    rows = db.execute(
        select(ProfessionalService, Service)
        .join(Service, Service.id == ProfessionalService.service_id)
        .where(
            ProfessionalService.professional_id == professional_id,
            Service.is_active.is_(True),
        )
        .order_by(Service.name)
    ).all()
    return [
        OfferedService(
            service_id=svc.id,
            name=svc.name,
            category=svc.category,
            duration_minutes=svc.duration_minutes,
            price_minor=offer.price_minor,
        )
        for offer, svc in rows
    ]


@router.get(
    "/services/{service_id}/professionals",
    summary="Verified professionals who offer a service",
)
def professionals_for_service(
    service_id: int,
    db: DbDep,
    paging: PageDep,
    city: Annotated[str | None, Query(max_length=80)] = None,
    sort: Literal["rating", "price"] = "rating",
) -> Page[ProfessionalCard]:
    get_service(service_id, db)
    ratings = _ratings().subquery()
    query = (
        select(
            User, ProfessionalProfile, ProfessionalService.price_minor, ratings.c.avg, ratings.c.n
        )
        .join(ProfessionalProfile, ProfessionalProfile.user_id == User.id)
        .join(ProfessionalService, ProfessionalService.professional_id == User.id)
        .outerjoin(ratings, ratings.c.professional_id == User.id)
        .where(
            ProfessionalService.service_id == service_id,
            ProfessionalProfile.verification_status == VerificationStatus.VERIFIED,
            User.is_blocked.is_(False),
        )
    )
    if city:
        query = query.where(func.lower(User.city) == city.strip().lower())
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    order = (
        [ratings.c.avg.desc().nulls_last(), ratings.c.n.desc().nulls_last(), User.id]
        if sort == "rating"
        else [ProfessionalService.price_minor, User.id]
    )
    rows = db.execute(query.order_by(*order).offset(paging.offset).limit(paging.page_size)).all()
    items = [
        ProfessionalCard(
            id=user.id,
            full_name=user.full_name,
            city=user.city,
            bio=profile.bio,
            experience_years=profile.experience_years,
            rating_average=round(float(avg), 2) if avg is not None else None,
            rating_count=n or 0,
            price_minor=price,
        )
        for user, profile, price, avg, n in rows
    ]
    return Page(items=items, total=total, page=paging.page, page_size=paging.page_size)


@router.get("/professionals/{professional_id}", summary="A verified professional's public profile")
def get_professional(professional_id: int, db: DbDep) -> ProfessionalCard:
    user = bookable_professional(db, professional_id)
    profile = user.profile
    assert profile is not None
    rating = db.execute(_ratings().where(Review.professional_id == professional_id)).one_or_none()
    return ProfessionalCard(
        id=user.id,
        full_name=user.full_name,
        city=user.city,
        bio=profile.bio,
        experience_years=profile.experience_years,
        rating_average=round(float(rating.avg), 2) if rating else None,
        rating_count=rating.n if rating else 0,
        services=_offers(db, user.id),
    )


@router.get("/professionals/{professional_id}/reviews", summary="Reviews, newest first")
def professional_reviews(professional_id: int, db: DbDep, paging: PageDep) -> Page[ReviewOut]:
    bookable_professional(db, professional_id)
    base = select(Review).where(Review.professional_id == professional_id)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    reviews = db.scalars(
        base.order_by(Review.created_at.desc(), Review.id.desc())
        .offset(paging.offset)
        .limit(paging.page_size)
    ).all()
    return Page(
        items=[
            ReviewOut(
                id=r.id,
                booking_id=r.booking_id,
                rating=r.rating,
                comment=r.comment,
                customer_name=r.customer.full_name.split(" ")[0],
                service_name=r.booking.service.name,
                created_at=r.created_at,
            )
            for r in reviews
        ],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.get(
    "/professionals/{professional_id}/slots",
    summary="Free start times for one service on one day",
)
def professional_slots(
    professional_id: int,
    service_id: int,
    day: date,
    db: DbDep,
    settings: SettingsDep,
) -> list[SlotOut]:
    user = bookable_professional(db, professional_id)
    offer = get_offer(db, user.id, service_id)
    slots = available_slots(db, settings, user.id, offer.service, day, datetime.now(UTC))
    return [SlotOut(starts_at=s.starts_at, ends_at=s.ends_at) for s in slots]
