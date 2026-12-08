from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from homecrew.models import BookingEvent, BookingStatus, Notification, Role, Service
from tests.helpers import Actor, booking_payload

Offer = Callable[..., tuple[Actor, Service, datetime]]


def book(client: TestClient, customer: Actor, pro: Actor, svc: Service, start: datetime) -> Any:
    return client.post(
        "/api/v1/bookings", json=booking_payload(pro, svc, start), headers=customer.headers
    )


def move(client: TestClient, actor: Actor, booking_id: int, action: str, reason: str = "") -> Any:
    body: dict[str, str] = {"action": action}
    if reason:
        body["reason"] = reason
    return client.post(
        f"/api/v1/bookings/{booking_id}/transitions", json=body, headers=actor.headers
    )


def test_slots_then_book_then_slot_disappears(
    client: TestClient, make_user: Callable[..., Actor], setup_offer: Offer
) -> None:
    pro, svc, start = setup_offer()
    customer = make_user(Role.CUSTOMER)
    day = start.date().isoformat()
    url = f"/api/v1/professionals/{pro.id}/slots?service_id={svc.id}&day={day}"
    before = [datetime.fromisoformat(s["starts_at"]) for s in client.get(url).json()]
    assert start in before

    response = book(client, customer, pro, svc, start)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "requested"
    assert body["price_minor"] == 60000
    assert body["allowed_actions"] == ["cancel"]
    assert body["professional"]["phone"] is None  # shared only after acceptance

    after = [datetime.fromisoformat(s["starts_at"]) for s in client.get(url).json()]
    assert start not in after
    # A one-hour job at 10:00 also blocks the 09:30 and 10:30 starts.
    assert start - timedelta(minutes=30) not in after
    assert start + timedelta(minutes=30) not in after


def test_full_lifecycle_records_events_and_notifies(
    client: TestClient, db: Session, make_user: Callable[..., Actor], setup_offer: Offer
) -> None:
    pro, svc, start = setup_offer()
    customer = make_user(Role.CUSTOMER)
    booking_id = book(client, customer, pro, svc, start).json()["id"]

    accepted = move(client, pro, booking_id, "accept")
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"
    assert accepted.json()["customer"]["phone"] is not None

    done = move(client, pro, booking_id, "complete")
    assert done.json()["status"] == "completed"

    events = db.scalars(
        select(BookingEvent.to_status).where(BookingEvent.booking_id == booking_id)
    ).all()
    assert events == [BookingStatus.REQUESTED, BookingStatus.ACCEPTED, BookingStatus.COMPLETED]
    kinds = set(db.scalars(select(Notification.kind)))
    assert {"booking_requested", "booking_accepted", "booking_completed"} <= kinds

    mine = client.get("/api/v1/bookings", headers=customer.headers).json()
    assert mine["total"] == 1
    theirs = client.get("/api/v1/bookings?status=completed", headers=pro.headers).json()
    assert theirs["total"] == 1


@pytest.mark.parametrize(
    ("path", "actor", "action"),
    [
        (["accept", "complete"], "pro", "accept"),  # completed -> accept
        (["accept", "complete"], "customer", "cancel"),  # completed -> cancel
        (["reject"], "pro", "accept"),  # rejected -> accept
        (["reject"], "pro", "complete"),  # rejected -> complete
        ([], "pro", "complete"),  # requested -> complete (skips accept)
        (["accept"], "pro", "reject"),  # accepted -> reject
        (["cancel"], "pro", "accept"),  # cancelled -> accept
        (["cancel"], "customer", "cancel"),  # cancelled -> cancel
    ],
)
def test_illegal_transitions_are_409(
    client: TestClient,
    make_user: Callable[..., Actor],
    setup_offer: Offer,
    path: list[str],
    actor: str,
    action: str,
) -> None:
    pro, svc, start = setup_offer()
    customer = make_user(Role.CUSTOMER)
    booking_id = book(client, customer, pro, svc, start).json()["id"]
    for step in path:
        who = customer if step == "cancel" else pro
        assert move(client, who, booking_id, step).status_code == 200
    response = move(client, pro if actor == "pro" else customer, booking_id, action)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "illegal_transition"


def test_wrong_party_cannot_move_a_booking(
    client: TestClient, make_user: Callable[..., Actor], setup_offer: Offer
) -> None:
    pro, svc, start = setup_offer()
    customer = make_user(Role.CUSTOMER)
    other_pro = make_user(Role.PROFESSIONAL)
    other_customer = make_user(Role.CUSTOMER)
    booking_id = book(client, customer, pro, svc, start).json()["id"]

    assert move(client, customer, booking_id, "accept").status_code == 403
    assert move(client, pro, booking_id, "cancel").status_code == 403
    # Bookings of other people do not exist as far as you can tell.
    assert move(client, other_pro, booking_id, "accept").status_code == 404
    assert move(client, other_customer, booking_id, "cancel").status_code == 404
    assert (
        client.get(f"/api/v1/bookings/{booking_id}", headers=other_customer.headers).status_code
        == 404
    )


def test_same_slot_twice_is_a_conflict_until_cancelled(
    client: TestClient, make_user: Callable[..., Actor], setup_offer: Offer
) -> None:
    pro, svc, start = setup_offer()
    first, second = make_user(Role.CUSTOMER), make_user(Role.CUSTOMER)
    booking_id = book(client, first, pro, svc, start).json()["id"]

    clash = book(client, second, pro, svc, start)
    assert clash.status_code == 409
    assert clash.json()["error"]["code"] == "slot_unavailable"
    overlap = book(client, second, pro, svc, start + timedelta(minutes=30))
    assert overlap.status_code == 409

    assert move(client, first, booking_id, "cancel", "Plans changed").status_code == 200
    assert book(client, second, pro, svc, start).status_code == 201


@pytest.mark.parametrize(
    "shift",
    [
        timedelta(hours=-4),  # 06:00, before the 09:00 window
        timedelta(hours=6, minutes=30),  # 16:30, a one-hour job would end after 17:00
        timedelta(minutes=10),  # 10:10, not on the half-hour grid
        timedelta(days=-3),  # in the past
        timedelta(days=60),  # beyond the booking horizon
    ],
)
def test_times_outside_availability_are_refused(
    client: TestClient,
    make_user: Callable[..., Actor],
    setup_offer: Offer,
    shift: timedelta,
) -> None:
    pro, svc, start = setup_offer()
    response = book(client, make_user(Role.CUSTOMER), pro, svc, start + shift)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "slot_unavailable"


def test_naive_datetime_is_refused(
    client: TestClient, make_user: Callable[..., Actor], setup_offer: Offer
) -> None:
    pro, svc, start = setup_offer()
    payload = booking_payload(pro, svc, start)
    payload["starts_at"] = start.replace(tzinfo=None).isoformat()
    response = client.post(
        "/api/v1/bookings", json=payload, headers=make_user(Role.CUSTOMER).headers
    )
    assert response.status_code == 422


def test_unverified_or_blocked_professionals_cannot_be_booked(
    client: TestClient, db: Session, make_user: Callable[..., Actor], setup_offer: Offer
) -> None:
    customer = make_user(Role.CUSTOMER)
    pending = make_user(Role.PROFESSIONAL, verified=False)
    pro, svc, start = setup_offer(professional=pending)
    assert book(client, customer, pro, svc, start).status_code == 404

    blocked = make_user(Role.PROFESSIONAL)
    pro2, svc2, start2 = setup_offer(professional=blocked)
    blocked.user.is_blocked = True
    db.commit()
    assert book(client, customer, pro2, svc2, start2).status_code == 404


def test_only_customers_book(
    client: TestClient, make_user: Callable[..., Actor], setup_offer: Offer
) -> None:
    pro, svc, start = setup_offer()
    other_pro = make_user(Role.PROFESSIONAL)
    assert book(client, other_pro, pro, svc, start).status_code == 403


def test_unverified_professional_cannot_accept(
    client: TestClient, db: Session, make_user: Callable[..., Actor], setup_offer: Offer
) -> None:
    from homecrew.models import ProfessionalProfile, VerificationStatus

    pro, svc, start = setup_offer()
    customer = make_user(Role.CUSTOMER)
    booking_id = book(client, customer, pro, svc, start).json()["id"]
    profile = db.get(ProfessionalProfile, pro.id)
    assert profile is not None
    profile.verification_status = VerificationStatus.REJECTED
    db.commit()
    assert move(client, pro, booking_id, "accept").status_code == 403


def test_review_rules(
    client: TestClient, make_user: Callable[..., Actor], setup_offer: Offer
) -> None:
    pro, svc, start = setup_offer()
    customer = make_user(Role.CUSTOMER)
    booking_id = book(client, customer, pro, svc, start).json()["id"]
    url = f"/api/v1/bookings/{booking_id}/review"
    review = {"rating": 5, "comment": "Quick and tidy"}

    early = client.post(url, json=review, headers=customer.headers)
    assert early.status_code == 409
    assert early.json()["error"]["code"] == "not_completed"

    move(client, pro, booking_id, "accept")
    move(client, pro, booking_id, "complete")
    assert client.post(url, json={"rating": 6}, headers=customer.headers).status_code == 422
    assert client.post(url, json=review, headers=pro.headers).status_code == 403
    created = client.post(url, json=review, headers=customer.headers)
    assert created.status_code == 201
    again = client.post(url, json=review, headers=customer.headers)
    assert again.json()["error"]["code"] == "already_reviewed"

    card = client.get(f"/api/v1/professionals/{pro.id}").json()
    assert card["rating_average"] == 5.0
    assert card["rating_count"] == 1
    reviews = client.get(f"/api/v1/professionals/{pro.id}/reviews").json()
    assert reviews["items"][0]["comment"] == "Quick and tidy"
