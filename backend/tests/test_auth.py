from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from homecrew.models import ProfessionalProfile, Role, User, VerificationStatus
from tests.helpers import PASSWORD, Actor


def register(client: TestClient, **overrides: object) -> Any:
    body: dict[str, object] = {
        "email": "Asha.Demo@Example.com",
        "password": PASSWORD,
        "full_name": "Asha Demo",
        "city": "Kochi",
    }
    body.update(overrides)
    return client.post("/api/v1/auth/register", json=body)


def test_register_customer_returns_token_and_normalises_email(client: TestClient) -> None:
    response = register(client)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == "asha.demo@example.com"
    assert body["user"]["role"] == "customer"
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["full_name"] == "Asha Demo"


def test_register_professional_creates_pending_profile(client: TestClient, db: Session) -> None:
    response = register(client, role="professional")
    assert response.status_code == 201
    user_id = response.json()["user"]["id"]
    profile = db.get(ProfessionalProfile, user_id)
    assert profile is not None
    assert profile.verification_status == VerificationStatus.PENDING


def test_cannot_register_as_admin(client: TestClient) -> None:
    response = register(client, role="admin")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_duplicate_email_is_a_conflict(client: TestClient) -> None:
    register(client)
    response = register(client, email="asha.demo@example.com")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_taken"


def test_weak_input_is_rejected_with_details(client: TestClient) -> None:
    response = register(client, password="short", email="not-an-email")
    assert response.status_code == 422
    error = response.json()["error"]
    fields = {tuple(d["loc"])[-1] for d in error["details"]}
    assert {"password", "email"} <= fields


def test_password_is_stored_as_argon2id(client: TestClient, db: Session) -> None:
    register(client)
    user = db.query(User).one()
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash


def test_login(client: TestClient) -> None:
    register(client)
    ok = client.post(
        "/api/v1/auth/login", json={"email": "ASHA.demo@example.com", "password": PASSWORD}
    )
    assert ok.status_code == 200
    assert ok.json()["user"]["email"] == "asha.demo@example.com"

    bad = client.post(
        "/api/v1/auth/login", json={"email": "asha.demo@example.com", "password": "wrong-one"}
    )
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "invalid_credentials"

    unknown = client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}
    )
    assert unknown.status_code == 401
    assert unknown.json()["error"]["code"] == "invalid_credentials"


def test_blocked_user_cannot_log_in_or_use_a_token(
    client: TestClient, db: Session, make_user: Callable[..., Actor]
) -> None:
    actor = make_user(Role.CUSTOMER)
    actor.user.is_blocked = True
    db.commit()
    login = client.post(
        "/api/v1/auth/login", json={"email": actor.user.email, "password": PASSWORD}
    )
    assert login.status_code == 403
    assert login.json()["error"]["code"] == "account_blocked"
    me = client.get("/api/v1/auth/me", headers=actor.headers)
    assert me.status_code == 403


def test_missing_or_bad_token(client: TestClient) -> None:
    missing = client.get("/api/v1/auth/me")
    assert missing.status_code == 401
    assert missing.headers["WWW-Authenticate"] == "Bearer"
    assert missing.json()["error"]["code"] == "not_authenticated"
    forged = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert forged.status_code == 401


def test_role_guards(client: TestClient, make_user: Callable[..., Actor]) -> None:
    customer = make_user(Role.CUSTOMER)
    professional = make_user(Role.PROFESSIONAL)
    admin = make_user(Role.ADMIN)
    assert client.get("/api/v1/admin/analytics", headers=customer.headers).status_code == 403
    assert client.get("/api/v1/admin/analytics", headers=professional.headers).status_code == 403
    assert client.get("/api/v1/admin/analytics", headers=admin.headers).status_code == 200
    assert client.get("/api/v1/me/profile", headers=customer.headers).status_code == 403
    assert client.get("/api/v1/me/profile", headers=professional.headers).status_code == 200


def test_login_is_rate_limited(client: TestClient) -> None:
    # The test settings allow 5 attempts a minute per client address.
    body = {"email": "nobody@example.com", "password": "wrong-password"}
    codes = [client.post("/api/v1/auth/login", json=body).status_code for _ in range(5)]
    assert codes == [401] * 5
    limited = client.post("/api/v1/auth/login", json=body)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"
    assert int(limited.headers["Retry-After"]) >= 1
    # Registration has its own budget.
    assert register(client).status_code == 201
