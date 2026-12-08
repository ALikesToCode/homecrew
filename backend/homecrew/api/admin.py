"""Admin: verify and block professionals, manage the catalogue, analytics and CSV exports."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import cast, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.types import Date

from homecrew.api.catalog import _escape_like, _offers
from homecrew.deps import AdminUser, DbDep, PageDep, SettingsDep
from homecrew.errors import ERROR_RESPONSES, AppError, conflict, not_found
from homecrew.models import (
    Booking,
    ExportStatus,
    Payment,
    PaymentStatus,
    ProfessionalProfile,
    ReportExport,
    Review,
    Role,
    Service,
    User,
    VerificationDocument,
    VerificationStatus,
)
from homecrew.notify import notify
from homecrew.schemas import (
    AdminProfessionalOut,
    AnalyticsOut,
    DayCount,
    DocumentOut,
    ExportOut,
    Page,
    RejectIn,
    ServiceCount,
    ServiceCreate,
    ServiceOut,
    ServiceUpdate,
    StatusCount,
    UserOut,
)

router = APIRouter(prefix="/admin", tags=["admin"], responses=ERROR_RESPONSES)


# --- professionals and users -------------------------------------------------


def _admin_professional(db: DbDep, profile: ProfessionalProfile) -> AdminProfessionalOut:
    count = db.scalar(
        select(func.count()).where(VerificationDocument.professional_id == profile.user_id)
    )
    return AdminProfessionalOut(
        user=UserOut.model_validate(profile.user),
        verification_status=profile.verification_status,
        rejection_reason=profile.rejection_reason,
        experience_years=profile.experience_years,
        document_count=count or 0,
        services=_offers(db, profile.user_id),
    )


@router.get("/professionals", summary="Professionals, filterable by verification status")
def list_professionals(
    db: DbDep,
    _: AdminUser,
    paging: PageDep,
    status: VerificationStatus | None = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
) -> Page[AdminProfessionalOut]:
    query = select(ProfessionalProfile).join(User, User.id == ProfessionalProfile.user_id)
    if status:
        query = query.where(ProfessionalProfile.verification_status == status)
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        query = query.where(
            or_(User.full_name.ilike(pattern, escape="\\"), User.email.ilike(pattern, escape="\\"))
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(User.created_at, User.id).offset(paging.offset).limit(paging.page_size)
    ).all()
    return Page(
        items=[_admin_professional(db, p) for p in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


def _profile(db: DbDep, user_id: int) -> ProfessionalProfile:
    profile = db.get(ProfessionalProfile, user_id)
    if profile is None:
        raise not_found("Professional")
    return profile


@router.get("/professionals/{user_id}/documents", summary="A professional's documents")
def professional_documents(user_id: int, db: DbDep, _: AdminUser) -> list[DocumentOut]:
    _profile(db, user_id)
    rows = db.scalars(
        select(VerificationDocument)
        .where(VerificationDocument.professional_id == user_id)
        .order_by(VerificationDocument.uploaded_at.desc())
    ).all()
    return [DocumentOut.model_validate(r) for r in rows]


@router.post("/professionals/{user_id}/verify", summary="Verify a professional")
def verify_professional(user_id: int, db: DbDep, _: AdminUser) -> AdminProfessionalOut:
    profile = _profile(db, user_id)
    has_documents = db.scalar(
        select(func.count()).where(VerificationDocument.professional_id == user_id)
    )
    if not has_documents:
        raise conflict("no_documents", "The professional has not uploaded any documents")
    profile.verification_status = VerificationStatus.VERIFIED
    profile.rejection_reason = None
    profile.verified_at = datetime.now(UTC)
    notify(db, user_id, "profile_verified", "Your profile is verified. You can now take jobs.")
    db.commit()
    return _admin_professional(db, profile)


@router.post("/professionals/{user_id}/reject", summary="Reject a professional's verification")
def reject_professional(
    user_id: int, data: RejectIn, db: DbDep, _: AdminUser
) -> AdminProfessionalOut:
    profile = _profile(db, user_id)
    profile.verification_status = VerificationStatus.REJECTED
    profile.rejection_reason = data.reason
    profile.verified_at = None
    notify(db, user_id, "profile_rejected", f"Verification was not approved: {data.reason}")
    db.commit()
    return _admin_professional(db, profile)


@router.get("/users", summary="All users")
def list_users(
    db: DbDep,
    _: AdminUser,
    paging: PageDep,
    role: Role | None = None,
    blocked: bool | None = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
) -> Page[UserOut]:
    query = select(User)
    if role:
        query = query.where(User.role == role)
    if blocked is not None:
        query = query.where(User.is_blocked.is_(blocked))
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        query = query.where(
            or_(User.full_name.ilike(pattern, escape="\\"), User.email.ilike(pattern, escape="\\"))
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(User.id).offset(paging.offset).limit(paging.page_size)).all()
    return Page(
        items=[UserOut.model_validate(u) for u in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


def _set_blocked(db: DbDep, admin: AdminUser, user_id: int, blocked: bool) -> UserOut:
    user = db.get(User, user_id)
    if user is None:
        raise not_found("User")
    if user.role == Role.ADMIN:
        raise AppError(409, "cannot_block_admin", "Admins cannot be blocked here")
    user.is_blocked = blocked
    db.commit()
    return UserOut.model_validate(user)


@router.post("/users/{user_id}/block", summary="Block a user; they are signed out at once")
def block_user(user_id: int, db: DbDep, admin: AdminUser) -> UserOut:
    return _set_blocked(db, admin, user_id, True)


@router.post("/users/{user_id}/unblock", summary="Unblock a user")
def unblock_user(user_id: int, db: DbDep, admin: AdminUser) -> UserOut:
    return _set_blocked(db, admin, user_id, False)


# --- catalogue ---------------------------------------------------------------


@router.get("/services", summary="The whole catalogue, inactive services included")
def all_services(db: DbDep, _: AdminUser, paging: PageDep) -> Page[ServiceOut]:
    total = db.scalar(select(func.count(Service.id))) or 0
    rows = db.scalars(
        select(Service)
        .order_by(Service.category, Service.name)
        .offset(paging.offset)
        .limit(paging.page_size)
    ).all()
    return Page(
        items=[ServiceOut.model_validate(s) for s in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.post("/services", status_code=201, summary="Add a service to the catalogue")
def create_service(data: ServiceCreate, db: DbDep, _: AdminUser) -> ServiceOut:
    service = Service(**data.model_dump())
    db.add(service)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("service_exists", "A service with this name already exists") from exc
    return ServiceOut.model_validate(service)


@router.patch("/services/{service_id}", summary="Edit or deactivate a service")
def update_service(service_id: int, data: ServiceUpdate, db: DbDep, _: AdminUser) -> ServiceOut:
    service = db.get(Service, service_id)
    if service is None:
        raise not_found("Service")
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(service, field, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("service_exists", "A service with this name already exists") from exc
    return ServiceOut.model_validate(service)


# --- analytics and exports ---------------------------------------------------


def _counts(db: DbDep, column: object, model: object) -> list[StatusCount]:
    rows = db.execute(select(column, func.count()).select_from(model).group_by(column)).all()  # type: ignore[call-overload]
    return [StatusCount(status=str(getattr(k, "value", k)), count=n) for k, n in rows]


@router.get("/analytics", summary="Headline numbers for the admin dashboard")
def analytics(db: DbDep, settings: SettingsDep, _: AdminUser) -> AnalyticsOut:
    tz = ZoneInfo(settings.timezone)
    today = datetime.now(tz).date()
    since = datetime.combine(today - timedelta(days=29), datetime.min.time(), tz)
    local_day = cast(func.timezone(settings.timezone, Booking.created_at), Date)
    per_day: dict[object, int] = {
        day: n
        for day, n in db.execute(
            select(local_day, func.count()).where(Booking.created_at >= since).group_by(local_day)
        )
    }
    days = [today - timedelta(days=offset) for offset in range(29, -1, -1)]
    top = db.execute(
        select(Service.id, Service.name, func.count(Booking.id).label("n"))
        .join(Booking, Booking.service_id == Service.id)
        .group_by(Service.id, Service.name)
        .order_by(func.count(Booking.id).desc(), Service.name)
        .limit(5)
    ).all()
    revenue = db.scalar(
        select(func.coalesce(func.sum(Payment.amount_minor), 0)).where(
            Payment.status == PaymentStatus.PAID
        )
    )
    average = db.scalar(select(func.avg(Review.rating)))
    return AnalyticsOut(
        users_by_role=_counts(db, User.role, User),
        professionals_by_status=_counts(
            db, ProfessionalProfile.verification_status, ProfessionalProfile
        ),
        bookings_by_status=_counts(db, Booking.status, Booking),
        bookings_last_30_days=[DayCount(day=d, bookings=per_day.get(d, 0)) for d in days],
        top_services=[ServiceCount(service_id=i, name=n, bookings=c) for i, n, c in top],
        revenue_minor=int(revenue or 0),
        currency=settings.currency,
        average_rating=round(float(average), 2) if average is not None else None,
    )


@router.post("/reports/bookings", status_code=202, summary="Start a CSV export of all bookings")
def start_export(request: Request, db: DbDep, admin: AdminUser) -> ExportOut:
    export = ReportExport(requested_by=admin.id, status=ExportStatus.PENDING)
    db.add(export)
    db.commit()
    request.app.state.task_queue.export_bookings(export.id)
    db.refresh(export)
    return ExportOut.model_validate(export)


@router.get("/reports", summary="Recent exports")
def list_exports(db: DbDep, _: AdminUser, paging: PageDep) -> Page[ExportOut]:
    total = db.scalar(select(func.count(ReportExport.id))) or 0
    rows = db.scalars(
        select(ReportExport)
        .order_by(ReportExport.id.desc())
        .offset(paging.offset)
        .limit(paging.page_size)
    ).all()
    return Page(
        items=[ExportOut.model_validate(r) for r in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.get("/reports/{export_id}", summary="One export's status")
def get_export(export_id: int, db: DbDep, _: AdminUser) -> ExportOut:
    export = db.get(ReportExport, export_id)
    if export is None:
        raise not_found("Export")
    return ExportOut.model_validate(export)


@router.get(
    "/reports/{export_id}/download",
    summary="Download a finished export",
    response_class=FileResponse,
)
def download_export(export_id: int, db: DbDep, settings: SettingsDep, _: AdminUser) -> FileResponse:
    export = db.get(ReportExport, export_id)
    if export is None or export.status != ExportStatus.READY or not export.file_name:
        raise not_found("Export")
    path = Path(settings.export_dir) / export.file_name
    if not path.is_file():
        raise not_found("Export file")
    return FileResponse(
        path,
        media_type="text/csv",
        filename=export.file_name,
        headers={"Cache-Control": "private, no-store"},
    )
