from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from homecrew.config import Settings
from homecrew.seed import DEMO_PASSWORD, seed


def test_seed_loads_a_usable_demo(client: TestClient, db: Session, settings: Settings) -> None:
    counts = seed(db, settings, datetime.now(UTC))
    assert counts == {"services": 10, "customers": 2, "professionals": 6, "bookings": 10}

    login = client.post(
        "/api/v1/auth/login", json={"email": "customer@example.com", "password": DEMO_PASSWORD}
    )
    assert login.status_code == 200
    plumbing = client.get("/api/v1/services?q=leak").json()["items"][0]
    pros = client.get(f"/api/v1/services/{plumbing['id']}/professionals").json()
    assert pros["total"] == 2
    assert all(p["rating_count"] >= 1 for p in pros["items"])
    # The pending professional is hidden from customers.
    assert client.get("/api/v1/services?q=repaint").json()["total"] == 1
    repaint = client.get("/api/v1/services?q=repaint").json()["items"][0]
    assert client.get(f"/api/v1/services/{repaint['id']}/professionals").json()["total"] == 0
