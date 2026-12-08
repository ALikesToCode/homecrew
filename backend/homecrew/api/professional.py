"""A professional's own profile, services, weekly availability and verification documents."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import delete, func, select

from homecrew.api.catalog import _offers
from homecrew.availability import windows_overlap
from homecrew.deps import CurrentUser, DbDep, ProfessionalUser, SettingsDep
from homecrew.errors import ERROR_RESPONSES, AppError, not_found
from homecrew.models import (
    AvailabilityWindow,
    DocumentKind,
    ProfessionalProfile,
    ProfessionalService,
    Role,
    Service,
    VerificationDocument,
    VerificationStatus,
)
from homecrew.schemas import (
    AvailabilityIn,
    AvailabilityOut,
    DocumentOut,
    OfferedService,
    OfferIn,
    ProfileOut,
    ProfileUpdate,
    UserOut,
)
from homecrew.storage import clean_filename, document_path, save_document

router = APIRouter(prefix="/me", tags=["professional"], responses=ERROR_RESPONSES)
documents_router = APIRouter(tags=["professional"], responses=ERROR_RESPONSES)

MAX_DOCUMENTS = 10
# Hard cap on the upload request body (applied in main.py); the configurable per-file
# limit is checked while saving.
UPLOAD_BODY_LIMIT = 10 * 1024 * 1024 + 64 * 1024
DOCUMENTS_PATH = "/me/documents"


def _profile(db: DbDep, user: ProfessionalUser) -> ProfessionalProfile:
    profile = db.get(ProfessionalProfile, user.id)
    if profile is None:
        raise not_found("Profile")
    return profile


def _profile_out(db: DbDep, profile: ProfessionalProfile) -> ProfileOut:
    return ProfileOut(
        user=UserOut.model_validate(profile.user),
        bio=profile.bio,
        experience_years=profile.experience_years,
        verification_status=profile.verification_status,
        rejection_reason=profile.rejection_reason,
        verified_at=profile.verified_at,
        services=_offers(db, profile.user_id),
    )


@router.get("/profile", summary="Your professional profile and verification status")
def get_profile(db: DbDep, user: ProfessionalUser) -> ProfileOut:
    return _profile_out(db, _profile(db, user))


@router.patch("/profile", summary="Update your profile")
def update_profile(data: ProfileUpdate, db: DbDep, user: ProfessionalUser) -> ProfileOut:
    profile = _profile(db, user)
    if data.bio is not None:
        profile.bio = data.bio
    if data.experience_years is not None:
        profile.experience_years = data.experience_years
    if data.phone is not None:
        user.phone = data.phone
    if data.city is not None:
        user.city = data.city
    db.commit()
    return _profile_out(db, profile)


@router.put("/services", summary="Replace the services you offer and your price for each")
def set_services(data: list[OfferIn], db: DbDep, user: ProfessionalUser) -> list[OfferedService]:
    if len(data) > 50:
        raise AppError(422, "validation_error", "Offer at most 50 services")
    ids = [offer.service_id for offer in data]
    if len(set(ids)) != len(ids):
        raise AppError(422, "validation_error", "Each service can be listed once")
    known = set(
        db.scalars(select(Service.id).where(Service.id.in_(ids), Service.is_active.is_(True)))
    )
    missing = sorted(set(ids) - known)
    if missing:
        raise AppError(
            422, "unknown_service", "Some services do not exist", details=[{"ids": missing}]
        )
    db.execute(delete(ProfessionalService).where(ProfessionalService.professional_id == user.id))
    db.add_all(
        ProfessionalService(
            professional_id=user.id, service_id=o.service_id, price_minor=o.price_minor
        )
        for o in data
    )
    db.commit()
    return _offers(db, user.id)


@router.get("/availability", summary="Your weekly availability windows")
def get_availability(db: DbDep, user: ProfessionalUser) -> list[AvailabilityOut]:
    rows = db.scalars(
        select(AvailabilityWindow)
        .where(AvailabilityWindow.professional_id == user.id)
        .order_by(AvailabilityWindow.weekday, AvailabilityWindow.start_time)
    ).all()
    return [AvailabilityOut.model_validate(r) for r in rows]


@router.put("/availability", summary="Replace your weekly availability windows")
def set_availability(
    data: list[AvailabilityIn], db: DbDep, user: ProfessionalUser
) -> list[AvailabilityOut]:
    if len(data) > 50:
        raise AppError(422, "validation_error", "Use at most 50 windows")
    for window in data:
        if window.start_time >= window.end_time:
            raise AppError(422, "validation_error", "A window must end after it starts")
    if windows_overlap([(w.weekday, w.start_time, w.end_time) for w in data]):
        raise AppError(422, "overlapping_windows", "Windows on the same day must not overlap")
    db.execute(delete(AvailabilityWindow).where(AvailabilityWindow.professional_id == user.id))
    db.add_all(
        AvailabilityWindow(
            professional_id=user.id,
            weekday=w.weekday,
            start_time=w.start_time,
            end_time=w.end_time,
        )
        for w in data
    )
    db.commit()
    return get_availability(db, user)


@router.get("/documents", summary="Your uploaded verification documents")
def list_documents(db: DbDep, user: ProfessionalUser) -> list[DocumentOut]:
    rows = db.scalars(
        select(VerificationDocument)
        .where(VerificationDocument.professional_id == user.id)
        .order_by(VerificationDocument.uploaded_at.desc())
    ).all()
    return [DocumentOut.model_validate(r) for r in rows]


@router.post(
    "/documents",
    status_code=201,
    summary="Upload a verification document (PDF, PNG or JPEG, up to 5 MB)",
)
def upload_document(
    file: Annotated[UploadFile, File()],
    kind: Annotated[DocumentKind, Form()],
    db: DbDep,
    settings: SettingsDep,
    user: ProfessionalUser,
) -> DocumentOut:
    profile = _profile(db, user)
    count = db.scalar(select(func.count()).where(VerificationDocument.professional_id == user.id))
    if (count or 0) >= MAX_DOCUMENTS:
        raise AppError(409, "too_many_documents", f"Upload at most {MAX_DOCUMENTS} documents")
    stored = save_document(file.file, settings.upload_dir, settings.max_upload_bytes)
    document = VerificationDocument(
        professional_id=user.id,
        kind=kind,
        original_name=clean_filename(file.filename),
        stored_name=stored.stored_name,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
    )
    db.add(document)
    # New evidence after a rejection puts the profile back in the review queue.
    if profile.verification_status == VerificationStatus.REJECTED:
        profile.verification_status = VerificationStatus.PENDING
        profile.rejection_reason = None
    db.commit()
    return DocumentOut.model_validate(document)


@documents_router.get(
    "/documents/{document_id}/file",
    summary="Download a verification document (its owner or an admin)",
    response_class=FileResponse,
)
def download_document(
    document_id: int, db: DbDep, settings: SettingsDep, user: CurrentUser
) -> FileResponse:
    document = db.get(VerificationDocument, document_id)
    if document is None or (user.role != Role.ADMIN and document.professional_id != user.id):
        raise not_found("Document")
    path = document_path(settings.upload_dir, document.stored_name)
    if not path.is_file():
        raise not_found("Document")
    return FileResponse(
        path,
        media_type=document.content_type,
        filename=document.original_name,
        content_disposition_type="attachment",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )
