from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections.abc import Callable
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest
import stripe
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from homecrew.main import create_app
from homecrew.models import Payment, PaymentStatus, Role, Service
from homecrew.payments import FakeProvider, InvalidWebhook, StripeProvider
from tests.helpers import Actor, booking_payload

WEBHOOK_SECRET = "whsec_unit"  # pragma: allowlist secret


def completed_booking(
    client: TestClient,
    make_user: Callable[..., Actor],
    setup_offer: Callable[..., tuple[Actor, Service, datetime]],
    *,
    complete: bool = True,
) -> tuple[Actor, Actor, int]:
    pro, svc, start = setup_offer()
    customer = make_user(Role.CUSTOMER)
    booking = client.post(
        "/api/v1/bookings", json=booking_payload(pro, svc, start), headers=customer.headers
    ).json()
    url = f"/api/v1/bookings/{booking['id']}/transitions"
    client.post(url, json={"action": "accept"}, headers=pro.headers)
    if complete:
        client.post(url, json={"action": "complete"}, headers=pro.headers)
    return customer, pro, booking["id"]


def test_fake_checkout_flow(
    client: TestClient,
    make_user: Callable[..., Actor],
    setup_offer: Callable[..., tuple[Actor, Service, datetime]],
) -> None:
    customer, _, booking_id = completed_booking(client, make_user, setup_offer)

    checkout = client.post(f"/api/v1/bookings/{booking_id}/payment", headers=customer.headers)
    assert checkout.status_code == 201, checkout.text
    body = checkout.json()
    payment_id = body["payment"]["id"]
    assert body["payment"]["status"] == "pending"
    assert body["payment"]["amount_minor"] == 60000
    assert body["checkout_url"] == f"http://frontend.test/checkout/fake/{payment_id}"

    stranger = make_user(Role.CUSTOMER)
    payment_url = f"/api/v1/payments/{payment_id}"
    assert client.get(payment_url, headers=customer.headers).json()["booking_id"] == booking_id
    assert client.get(payment_url, headers=stranger.headers).status_code == 404
    confirm_url = f"{payment_url}/confirm"
    assert client.post(confirm_url, headers=stranger.headers).status_code == 404

    confirmed = client.post(confirm_url, headers=customer.headers)
    assert confirmed.json()["status"] == "paid"
    assert confirmed.json()["paid_at"] is not None

    again = client.post(f"/api/v1/bookings/{booking_id}/payment", headers=customer.headers)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_paid"
    booking = client.get(f"/api/v1/bookings/{booking_id}", headers=customer.headers).json()
    assert booking["payment_status"] == "paid"


def test_payment_waits_for_completion(
    client: TestClient,
    make_user: Callable[..., Actor],
    setup_offer: Callable[..., tuple[Actor, Service, datetime]],
) -> None:
    customer, pro, booking_id = completed_booking(client, make_user, setup_offer, complete=False)
    response = client.post(f"/api/v1/bookings/{booking_id}/payment", headers=customer.headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "payment_not_due"
    assert (
        client.post(f"/api/v1/bookings/{booking_id}/payment", headers=pro.headers).status_code
        == 403
    )


def test_retrying_checkout_reuses_the_payment(
    client: TestClient,
    db: Session,
    make_user: Callable[..., Actor],
    setup_offer: Callable[..., tuple[Actor, Service, datetime]],
) -> None:
    customer, _, booking_id = completed_booking(client, make_user, setup_offer)
    first = client.post(f"/api/v1/bookings/{booking_id}/payment", headers=customer.headers)
    second = client.post(f"/api/v1/bookings/{booking_id}/payment", headers=customer.headers)
    assert first.json()["payment"]["id"] == second.json()["payment"]["id"]
    assert db.query(Payment).count() == 1


def test_fake_provider_never_accepts_webhooks() -> None:
    with pytest.raises(InvalidWebhook):
        FakeProvider("http://x").parse_webhook(b"{}", None)


# --- Stripe adapter, with the HTTP side replaced by a stand-in ---------------


class StubSessions:
    def __init__(self) -> None:
        self.created: list[dict[str, Any]] = []
        self.payment_status = "unpaid"
        self.status = "open"

    def create(self, params: dict[str, Any], options: dict[str, Any]) -> Any:
        self.created.append(params)
        return SimpleNamespace(id="cs_test_1", url="https://checkout.stripe.test/cs_test_1")

    def retrieve(self, session_id: str) -> Any:
        return SimpleNamespace(
            id=session_id, status=self.status, payment_status=self.payment_status
        )


class StubStripeClient:
    """Real webhook verification (``construct_event``), stubbed network calls."""

    def __init__(self) -> None:
        self.sessions = StubSessions()
        self.v1 = SimpleNamespace(checkout=SimpleNamespace(sessions=self.sessions))
        self._real = stripe.StripeClient("sk_test_unit")  # pragma: allowlist secret

    def construct_event(self, payload: bytes, signature: str, secret: str) -> Any:
        return self._real.construct_event(payload, signature, secret)


def sign(payload: bytes, secret: str = WEBHOOK_SECRET, at: int | None = None) -> str:
    timestamp = at or int(time.time())
    digest = hmac.new(
        secret.encode(), f"{timestamp}.".encode() + payload, hashlib.sha256
    ).hexdigest()
    return f"t={timestamp},v1={digest}"


def session_event(session_id: str, payment_status: str = "paid") -> bytes:
    return json.dumps(
        {
            "id": "evt_test_1",
            "object": "event",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": session_id,
                    "object": "checkout.session",
                    "status": "complete",
                    "payment_status": payment_status,
                }
            },
        }
    ).encode()


def test_stripe_checkout_request_shape() -> None:
    client = StubStripeClient()
    provider = StripeProvider(client, WEBHOOK_SECRET)
    session = provider.create_checkout(
        payment_id=7,
        amount_minor=60000,
        currency="INR",
        description="Booking #3",
        success_url="https://app/payments/7/return",
        cancel_url="https://app/bookings/3",
    )
    assert session.provider_ref == "cs_test_1"
    params = client.sessions.created[0]
    assert params["mode"] == "payment"
    assert params["line_items"][0]["price_data"] == {
        "currency": "inr",
        "unit_amount": 60000,
        "product_data": {"name": "Booking #3"},
    }
    assert params["metadata"] == {"payment_id": "7"}

    assert provider.fetch_status("cs_test_1") == PaymentStatus.PENDING
    client.sessions.payment_status = "paid"
    assert provider.fetch_status("cs_test_1") == PaymentStatus.PAID
    client.sessions.payment_status, client.sessions.status = "unpaid", "expired"
    assert provider.fetch_status("cs_test_1") == PaymentStatus.FAILED


def test_stripe_webhook_signature_is_checked() -> None:
    provider = StripeProvider(StubStripeClient(), WEBHOOK_SECRET)
    payload = session_event("cs_test_1")
    result = provider.parse_webhook(payload, sign(payload))
    assert result is not None
    assert result.provider_ref == "cs_test_1"
    assert result.status == PaymentStatus.PAID

    with pytest.raises(InvalidWebhook):
        provider.parse_webhook(payload, sign(payload, secret="whsec_other"))
    with pytest.raises(InvalidWebhook):
        provider.parse_webhook(payload, sign(payload, at=int(time.time()) - 3600))
    with pytest.raises(InvalidWebhook):
        provider.parse_webhook(payload, None)


def test_stripe_webhook_marks_payment_paid(
    settings: Any,
    db: Session,
    make_user: Callable[..., Actor],
    setup_offer: Callable[..., tuple[Actor, Service, datetime]],
) -> None:
    app = create_app(settings)
    stub = StubStripeClient()
    app.state.payment_provider = StripeProvider(stub, WEBHOOK_SECRET)
    with TestClient(app) as client:
        customer, _, booking_id = completed_booking(client, make_user, setup_offer)
        checkout = client.post(f"/api/v1/bookings/{booking_id}/payment", headers=customer.headers)
        assert checkout.json()["checkout_url"].startswith("https://checkout.stripe.test/")

        payload = session_event("cs_test_1")
        url = "/api/v1/payments/webhooks/stripe"
        forged = client.post(url, content=payload, headers={"Stripe-Signature": "t=1,v1=00"})
        assert forged.status_code == 400
        assert forged.json()["error"]["code"] == "invalid_signature"

        ok = client.post(url, content=payload, headers={"Stripe-Signature": sign(payload)})
        assert ok.status_code == 200
        # Delivered twice: still one paid payment.
        client.post(url, content=payload, headers={"Stripe-Signature": sign(payload)})

    payment = db.query(Payment).one()
    assert payment.status == PaymentStatus.PAID
    assert payment.provider == "stripe"


def test_webhook_route_is_closed_with_the_fake_provider(client: TestClient) -> None:
    response = client.post("/api/v1/payments/webhooks/stripe", content=b"{}")
    assert response.status_code == 404
