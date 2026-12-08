"""Payment providers behind one interface.

``FakeProvider`` is the default: it needs no account and approves every payment
that reaches its return page. ``StripeProvider`` uses Stripe Checkout in test
mode with keys from the environment. Nothing else in the app knows which one runs.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Protocol

import stripe

from homecrew.config import Settings
from homecrew.models import PaymentStatus


@dataclass(frozen=True)
class CheckoutSession:
    provider_ref: str
    redirect_url: str


@dataclass(frozen=True)
class WebhookResult:
    provider_ref: str
    status: PaymentStatus


class InvalidWebhook(Exception):
    pass


class PaymentProvider(Protocol):
    name: str

    def create_checkout(
        self,
        *,
        payment_id: int,
        amount_minor: int,
        currency: str,
        description: str,
        success_url: str,
        cancel_url: str,
    ) -> CheckoutSession: ...

    def fetch_status(self, provider_ref: str) -> PaymentStatus: ...

    def parse_webhook(self, payload: bytes, signature: str | None) -> WebhookResult | None: ...


class FakeProvider:
    """Stands in for a gateway in development and tests. The checkout page is part of the SPA."""

    name = "fake"

    def __init__(self, frontend_url: str) -> None:
        self.frontend_url = frontend_url.rstrip("/")

    def create_checkout(
        self,
        *,
        payment_id: int,
        amount_minor: int,
        currency: str,
        description: str,
        success_url: str,
        cancel_url: str,
    ) -> CheckoutSession:
        ref = f"fake_{uuid.uuid4().hex}"
        return CheckoutSession(ref, f"{self.frontend_url}/checkout/fake/{payment_id}")

    def fetch_status(self, provider_ref: str) -> PaymentStatus:
        return PaymentStatus.PAID

    def parse_webhook(self, payload: bytes, signature: str | None) -> WebhookResult | None:
        raise InvalidWebhook("The fake provider does not send webhooks")


class StripeProvider:
    """Stripe Checkout. Use test-mode keys; amounts are in the currency's minor unit."""

    name = "stripe"

    def __init__(self, client: Any, webhook_secret: str) -> None:
        self.client = client
        self.webhook_secret = webhook_secret

    def create_checkout(
        self,
        *,
        payment_id: int,
        amount_minor: int,
        currency: str,
        description: str,
        success_url: str,
        cancel_url: str,
    ) -> CheckoutSession:
        session = self.client.v1.checkout.sessions.create(
            params={
                "mode": "payment",
                "line_items": [
                    {
                        "quantity": 1,
                        "price_data": {
                            "currency": currency.lower(),
                            "unit_amount": amount_minor,
                            "product_data": {"name": description},
                        },
                    }
                ],
                "success_url": success_url,
                "cancel_url": cancel_url,
                "client_reference_id": str(payment_id),
                "metadata": {"payment_id": str(payment_id)},
            },
            options={"idempotency_key": f"homecrew-payment-{payment_id}-{uuid.uuid4().hex}"},
        )
        return CheckoutSession(provider_ref=session.id, redirect_url=session.url)

    def fetch_status(self, provider_ref: str) -> PaymentStatus:
        session = self.client.v1.checkout.sessions.retrieve(provider_ref)
        return _session_status(session.status, session.payment_status)

    def parse_webhook(self, payload: bytes, signature: str | None) -> WebhookResult | None:
        try:
            event = self.client.construct_event(payload, signature or "", self.webhook_secret)
        except (ValueError, stripe.SignatureVerificationError) as exc:
            raise InvalidWebhook(str(exc)) from exc
        if not event.type.startswith("checkout.session."):
            return None
        session = event.data.object
        return WebhookResult(
            provider_ref=session["id"],
            status=_session_status(session["status"], session["payment_status"]),
        )


def _session_status(status: str | None, payment_status: str | None) -> PaymentStatus:
    if payment_status in ("paid", "no_payment_required"):
        return PaymentStatus.PAID
    if status == "expired":
        return PaymentStatus.FAILED
    return PaymentStatus.PENDING


def build_provider(settings: Settings) -> PaymentProvider:
    if settings.payment_provider == "stripe":
        assert settings.stripe_secret_key
        assert settings.stripe_webhook_secret
        client = stripe.StripeClient(settings.stripe_secret_key.get_secret_value())
        return StripeProvider(client, settings.stripe_webhook_secret.get_secret_value())
    return FakeProvider(settings.frontend_url)
