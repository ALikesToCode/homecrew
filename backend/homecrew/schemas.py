"""Request and response models. These define the public API contract and the OpenAPI schema."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from homecrew.booking_states import BookingAction
from homecrew.models import (
    BookingStatus,
    DocumentKind,
    ExportStatus,
    PaymentStatus,
    Role,
    VerificationStatus,
)


def _lower(value: str) -> str:
    return value.strip().lower()


Email = Annotated[EmailStr, AfterValidator(_lower)]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9 ]{7,20}$")]
City = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int


# --- auth -------------------------------------------------------------------


class RegisterIn(BaseModel):
    email: Email
    password: Password
    full_name: Name
    role: Literal[Role.CUSTOMER, Role.PROFESSIONAL] = Role.CUSTOMER
    phone: Phone | None = None
    city: City | None = None


class LoginIn(BaseModel):
    # Not validated as an address: an unusual stored address must still be able to sign in.
    email: Annotated[str, StringConstraints(min_length=3, max_length=254), AfterValidator(_lower)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class UserOut(ORM):
    id: int
    email: str
    full_name: str
    role: Role
    phone: str | None
    city: str | None
    is_blocked: bool
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105  (a scheme name, not a secret)
    expires_in: int
    user: UserOut


# --- catalogue --------------------------------------------------------------


class ServiceOut(ORM):
    id: int
    name: str
    category: str
    description: str
    base_price_minor: int
    duration_minutes: int
    is_active: bool


class ServiceCreate(BaseModel):
    name: Name
    category: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    base_price_minor: int = Field(gt=0, le=10_000_000)
    duration_minutes: int = Field(ge=15, le=480, multiple_of=15)


class ServiceUpdate(BaseModel):
    name: Name | None = None
    category: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)] | None
    ) = None
    description: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None
    ) = None
    base_price_minor: int | None = Field(default=None, gt=0, le=10_000_000)
    duration_minutes: int | None = Field(default=None, ge=15, le=480, multiple_of=15)
    is_active: bool | None = None


# --- professionals ----------------------------------------------------------


class OfferedService(BaseModel):
    service_id: int
    name: str
    category: str
    duration_minutes: int
    price_minor: int


class ProfessionalCard(BaseModel):
    """What a customer sees when choosing a professional."""

    id: int
    full_name: str
    city: str | None
    bio: str
    experience_years: int
    rating_average: float | None
    rating_count: int
    price_minor: int | None = None
    services: list[OfferedService] = []


class ProfileOut(BaseModel):
    user: UserOut
    bio: str
    experience_years: int
    verification_status: VerificationStatus
    rejection_reason: str | None
    verified_at: datetime | None
    services: list[OfferedService]


class ProfileUpdate(BaseModel):
    bio: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
    experience_years: int | None = Field(default=None, ge=0, le=60)
    phone: Phone | None = None
    city: City | None = None


class OfferIn(BaseModel):
    service_id: int
    price_minor: int = Field(gt=0, le=10_000_000)


class AvailabilityIn(BaseModel):
    weekday: int = Field(ge=0, le=6, description="0 = Monday")
    start_time: time
    end_time: time


class AvailabilityOut(ORM):
    weekday: int
    start_time: time
    end_time: time


class SlotOut(BaseModel):
    starts_at: datetime
    ends_at: datetime


class DocumentOut(ORM):
    id: int
    kind: DocumentKind
    original_name: str
    content_type: str
    size_bytes: int
    uploaded_at: datetime


# --- bookings ---------------------------------------------------------------


class BookingCreate(BaseModel):
    professional_id: int
    service_id: int
    starts_at: datetime
    address: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=300)]
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


class TransitionIn(BaseModel):
    action: BookingAction
    reason: ShortText | None = None


class PartyOut(BaseModel):
    id: int
    full_name: str
    phone: str | None = None


class BookingOut(BaseModel):
    id: int
    status: BookingStatus
    service: ServiceOut
    customer: PartyOut
    professional: PartyOut
    starts_at: datetime
    ends_at: datetime
    price_minor: int
    currency: str
    address: str
    notes: str
    status_reason: str | None
    payment_status: PaymentStatus | None
    review_rating: int | None
    allowed_actions: list[BookingAction]
    created_at: datetime


# --- payments and reviews ---------------------------------------------------


class PaymentOut(ORM):
    id: int
    booking_id: int
    amount_minor: int
    currency: str
    provider: str
    status: PaymentStatus
    paid_at: datetime | None


class CheckoutOut(BaseModel):
    payment: PaymentOut
    checkout_url: str


class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""


class ReviewOut(BaseModel):
    id: int
    booking_id: int
    rating: int
    comment: str
    customer_name: str
    service_name: str
    created_at: datetime


# --- notifications ----------------------------------------------------------


class NotificationOut(ORM):
    id: int
    kind: str
    message: str
    booking_id: int | None
    created_at: datetime
    read_at: datetime | None


# --- admin ------------------------------------------------------------------


class AdminProfessionalOut(BaseModel):
    user: UserOut
    verification_status: VerificationStatus
    rejection_reason: str | None
    experience_years: int
    document_count: int
    services: list[OfferedService]


class RejectIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class StatusCount(BaseModel):
    status: str
    count: int


class ServiceCount(BaseModel):
    service_id: int
    name: str
    bookings: int


class DayCount(BaseModel):
    day: date
    bookings: int


class AnalyticsOut(BaseModel):
    users_by_role: list[StatusCount]
    professionals_by_status: list[StatusCount]
    bookings_by_status: list[StatusCount]
    bookings_last_30_days: list[DayCount]
    top_services: list[ServiceCount]
    revenue_minor: int
    currency: str
    average_rating: float | None


class ExportOut(ORM):
    id: int
    status: ExportStatus
    row_count: int | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class HealthOut(BaseModel):
    status: Literal["ok", "unavailable"]
    checks: dict[str, str] = {}
