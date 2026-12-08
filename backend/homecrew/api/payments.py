"""Paying for a completed booking through the configured payment provider."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from homecrew.bookings import visible_booking
from homecrew.deps import CustomerUser, DbDep, SettingsDep
from homecrew.errors import ERROR_RESPONSES, AppError, conflict, not_found
from homecrew.models import Booking, BookingStatus, Payment, PaymentStatus
from homecrew.notify import notify
from homecrew.payments import InvalidWebhook, PaymentProvider, WebhookResult
from homecrew.schemas import CheckoutOut, PaymentOut

router = APIRouter(tags=["payments"], responses=ERROR_RESPONSES)
log = structlog.get_logger(__name__)


def get_provider(request: Request) -> PaymentProvider:
    provider: PaymentProvider = request.app.state.payment_provider
    return provider


ProviderDep = Annotated[PaymentProvider, Depends(get_provider)]


def _mark_paid(db: Session, payment: Payment, booking: Booking) -> None:
    if payment.status == PaymentStatus.PAID:
        return
    payment.status = PaymentStatus.PAID
    payment.paid_at = datetime.now(UTC)
    notify(
        db,
        booking.professional_id,
        "payment_received",
        f"Payment received for booking #{booking.id}",
        booking.id,
    )
    log.info("payment.paid", payment_id=payment.id, booking_id=booking.id)


@router.post(
    "/bookings/{booking_id}/payment",
    status_code=201,
    summary="Start checkout for a completed booking",
)
def start_checkout(
    booking_id: int,
    db: DbDep,
    settings: SettingsDep,
    provider: ProviderDep,
    customer: CustomerUser,
) -> CheckoutOut:
    booking = visible_booking(db, customer, booking_id, lock=True)
    if booking.customer_id != customer.id:
        raise not_found("Booking")
    if booking.status != BookingStatus.COMPLETED:
        raise conflict("payment_not_due", "Payment opens once the job is marked done")
    payment = booking.payment
    if payment is not None and payment.status == PaymentStatus.PAID:
        raise conflict("already_paid", "This booking is already paid")
    if payment is None:
        payment = Payment(
            booking_id=booking.id,
            amount_minor=booking.price_minor,
            currency=settings.currency,
            provider=provider.name,
            status=PaymentStatus.PENDING,
        )
        db.add(payment)
        db.flush()
    payment.provider = provider.name
    payment.status = PaymentStatus.PENDING
    frontend = settings.frontend_url.rstrip("/")
    session = provider.create_checkout(
        payment_id=payment.id,
        amount_minor=payment.amount_minor,
        currency=payment.currency,
        description=f"HomeCrew booking #{booking.id}: {booking.service.name}",
        success_url=f"{frontend}/payments/{payment.id}/return",
        cancel_url=f"{frontend}/bookings/{booking.id}",
    )
    payment.provider_ref = session.provider_ref
    db.commit()
    return CheckoutOut(
        payment=PaymentOut.model_validate(payment), checkout_url=session.redirect_url
    )


@router.get("/payments/{payment_id}", summary="One of your payments")
def get_payment(payment_id: int, db: DbDep, customer: CustomerUser) -> PaymentOut:
    payment = db.get(Payment, payment_id)
    if payment is None or payment.booking.customer_id != customer.id:
        raise not_found("Payment")
    return PaymentOut.model_validate(payment)


@router.post("/payments/{payment_id}/confirm", summary="Check a payment's status with the provider")
def confirm_payment(
    payment_id: int, db: DbDep, provider: ProviderDep, customer: CustomerUser
) -> PaymentOut:
    payment = db.execute(
        select(Payment).where(Payment.id == payment_id).with_for_update()
    ).scalar_one_or_none()
    if payment is None or payment.booking.customer_id != customer.id:
        raise not_found("Payment")
    if payment.status != PaymentStatus.PAID:
        if payment.provider != provider.name or payment.provider_ref is None:
            raise conflict("provider_mismatch", "Start checkout again")
        status = provider.fetch_status(payment.provider_ref)
        if status == PaymentStatus.PAID:
            _mark_paid(db, payment, payment.booking)
        elif status == PaymentStatus.FAILED:
            payment.status = PaymentStatus.FAILED
        db.commit()
    return PaymentOut.model_validate(payment)


@router.post(
    "/payments/webhooks/stripe",
    summary="Stripe webhook (signature-checked)",
)
async def stripe_webhook(
    request: Request,
    provider: ProviderDep,
    stripe_signature: Annotated[str | None, Header(alias="Stripe-Signature")] = None,
) -> dict[str, bool]:
    if provider.name != "stripe":
        raise not_found("Webhook")
    payload = await request.body()
    try:
        result = provider.parse_webhook(payload, stripe_signature)
    except InvalidWebhook as exc:
        raise AppError(400, "invalid_signature", "Webhook signature check failed") from exc
    if result is not None:
        await run_in_threadpool(_apply_webhook, request.app.state.session_factory, result)
    return {"received": True}


def _apply_webhook(session_factory: sessionmaker[Session], result: WebhookResult) -> None:
    with session_factory() as db:
        payment = db.execute(
            select(Payment).where(Payment.provider_ref == result.provider_ref).with_for_update()
        ).scalar_one_or_none()
        if payment is None:
            log.warning("payment.webhook_unknown_ref")
            return
        if result.status == PaymentStatus.PAID:
            _mark_paid(db, payment, payment.booking)
        elif result.status == PaymentStatus.FAILED and payment.status != PaymentStatus.PAID:
            payment.status = PaymentStatus.FAILED
        db.commit()
