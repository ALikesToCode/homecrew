from __future__ import annotations

import csv
import io
from collections.abc import Callable
from datetime import datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from homecrew.models import Role, Service
from tests.helpers import Actor, booking_payload

PDF = b"%PDF-1.7\n" + b"0" * 64


def test_verification_flow(client: TestClient, make_user: Callable[..., Actor]) -> None:
    admin = make_user(Role.ADMIN)
    pro = make_user(Role.PROFESSIONAL, verified=False)
    base = f"/api/v1/admin/professionals/{pro.id}"

    pending = client.get("/api/v1/admin/professionals?status=pending", headers=admin.headers)
    assert [p["user"]["id"] for p in pending.json()["items"]] == [pro.id]

    no_docs = client.post(f"{base}/verify", headers=admin.headers)
    assert no_docs.status_code == 409
    assert no_docs.json()["error"]["code"] == "no_documents"

    client.post(
        "/api/v1/me/documents",
        files={"file": ("id.pdf", PDF, "application/pdf")},
        data={"kind": "id_proof"},
        headers=pro.headers,
    )
    docs = client.get(f"{base}/documents", headers=admin.headers).json()
    assert len(docs) == 1

    rejected = client.post(
        f"{base}/reject", json={"reason": "Name does not match"}, headers=admin.headers
    )
    assert rejected.json()["verification_status"] == "rejected"
    profile = client.get("/api/v1/me/profile", headers=pro.headers).json()
    assert profile["rejection_reason"] == "Name does not match"

    verified = client.post(f"{base}/verify", headers=admin.headers)
    assert verified.status_code == 200
    assert verified.json()["verification_status"] == "verified"
    assert client.get(f"/api/v1/professionals/{pro.id}").status_code == 200


def test_blocking_signs_the_user_out(client: TestClient, make_user: Callable[..., Actor]) -> None:
    admin = make_user(Role.ADMIN)
    other_admin = make_user(Role.ADMIN)
    customer = make_user(Role.CUSTOMER)
    assert client.get("/api/v1/auth/me", headers=customer.headers).status_code == 200

    blocked = client.post(f"/api/v1/admin/users/{customer.id}/block", headers=admin.headers)
    assert blocked.json()["is_blocked"] is True
    assert client.get("/api/v1/auth/me", headers=customer.headers).status_code == 403

    listed = client.get("/api/v1/admin/users?blocked=true", headers=admin.headers).json()
    assert [u["id"] for u in listed["items"]] == [customer.id]

    client.post(f"/api/v1/admin/users/{customer.id}/unblock", headers=admin.headers)
    assert client.get("/api/v1/auth/me", headers=customer.headers).status_code == 200

    refused = client.post(f"/api/v1/admin/users/{other_admin.id}/block", headers=admin.headers)
    assert refused.status_code == 409


def test_catalogue_management(client: TestClient, make_user: Callable[..., Actor]) -> None:
    admin = make_user(Role.ADMIN)
    body = {
        "name": "Deep cleaning",
        "category": "Cleaning",
        "description": "Whole-home clean",
        "base_price_minor": 249900,
        "duration_minutes": 180,
    }
    created = client.post("/api/v1/admin/services", json=body, headers=admin.headers)
    assert created.status_code == 201
    service_id = created.json()["id"]
    duplicate = client.post("/api/v1/admin/services", json=body, headers=admin.headers)
    assert duplicate.json()["error"]["code"] == "service_exists"
    odd = client.post(
        "/api/v1/admin/services",
        json={**body, "name": "Odd", "duration_minutes": 50},
        headers=admin.headers,
    )
    assert odd.status_code == 422

    public = client.get("/api/v1/services?q=clean").json()
    assert [s["id"] for s in public["items"]] == [service_id]

    client.patch(
        f"/api/v1/admin/services/{service_id}", json={"is_active": False}, headers=admin.headers
    )
    assert client.get("/api/v1/services?q=clean").json()["total"] == 0
    assert client.get(f"/api/v1/services/{service_id}").status_code == 404
    everything = client.get("/api/v1/admin/services", headers=admin.headers).json()
    assert everything["total"] == 1


def test_service_search_and_pagination(
    client: TestClient, make_service: Callable[..., Service]
) -> None:
    for i in range(5):
        make_service(name=f"Tap fitting {i}", category="Plumbing")
    make_service(name="Fan repair", category="Electrical")
    page = client.get("/api/v1/services?page=2&page_size=2&category=plumbing").json()
    assert page["total"] == 5
    assert page["page"] == 2
    assert len(page["items"]) == 2
    assert client.get("/api/v1/services?q=100%25").json()["total"] == 0  # % is literal
    assert client.get("/api/v1/services/categories").json() == ["Electrical", "Plumbing"]
    too_big = client.get("/api/v1/services?page_size=500")
    assert too_big.status_code == 422


def test_analytics_and_csv_export(
    client: TestClient,
    db: Session,
    make_user: Callable[..., Actor],
    setup_offer: Callable[..., tuple[Actor, Service, datetime]],
) -> None:
    admin = make_user(Role.ADMIN)
    pro, svc, start = setup_offer()
    customer = make_user(Role.CUSTOMER, name="=HYPERLINK(evil) Demo")
    booking = client.post(
        "/api/v1/bookings", json=booking_payload(pro, svc, start), headers=customer.headers
    ).json()
    url = f"/api/v1/bookings/{booking['id']}/transitions"
    client.post(url, json={"action": "accept"}, headers=pro.headers)
    client.post(url, json={"action": "complete"}, headers=pro.headers)
    payment = client.post(f"/api/v1/bookings/{booking['id']}/payment", headers=customer.headers)
    client.post(
        f"/api/v1/payments/{payment.json()['payment']['id']}/confirm", headers=customer.headers
    )
    client.post(
        f"/api/v1/bookings/{booking['id']}/review", json={"rating": 4}, headers=customer.headers
    )

    stats = client.get("/api/v1/admin/analytics", headers=admin.headers).json()
    assert {"status": "completed", "count": 1} in stats["bookings_by_status"]
    assert stats["revenue_minor"] == 60000
    assert stats["average_rating"] == 4.0
    assert stats["top_services"][0]["bookings"] == 1
    assert len(stats["bookings_last_30_days"]) == 30
    assert sum(d["bookings"] for d in stats["bookings_last_30_days"]) == 1

    started = client.post("/api/v1/admin/reports/bookings", headers=admin.headers)
    assert started.status_code == 202
    export_id = started.json()["id"]
    status = client.get(f"/api/v1/admin/reports/{export_id}", headers=admin.headers).json()
    assert status["status"] == "ready"
    assert status["row_count"] == 1

    download = client.get(f"/api/v1/admin/reports/{export_id}/download", headers=admin.headers)
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(download.text)))
    assert rows[0]["status"] == "completed"
    assert rows[0]["payment_status"] == "paid"
    assert rows[0]["rating"] == "4"
    # Cells that a spreadsheet would run as a formula are defused.
    assert rows[0]["customer"].startswith("'=")

    assert (
        client.get(
            f"/api/v1/admin/reports/{export_id}/download", headers=customer.headers
        ).status_code
        == 403
    )
