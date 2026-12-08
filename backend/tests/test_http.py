"""Cross-cutting HTTP behaviour: health checks, CORS, the error envelope and request ids."""

from __future__ import annotations

from fastapi.testclient import TestClient

from homecrew.config import Settings
from homecrew.main import create_app


def test_live_and_ready(client: TestClient) -> None:
    assert client.get("/health/live").json()["status"] == "ok"
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ok", "checks": {"database": "ok"}}


def test_ready_reports_a_dead_dependency(settings: Settings) -> None:
    broken = settings.model_copy(update={"redis_url": "redis://127.0.0.1:1/0"})
    with TestClient(create_app(broken)) as client:
        response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"] == {"database": "ok", "redis": "unavailable"}


def test_cors_allows_only_configured_origins(client: TestClient) -> None:
    allowed = client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": "http://frontend.test",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,authorization",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://frontend.test"
    assert "access-control-allow-credentials" not in allowed.headers

    denied = client.options(
        "/api/v1/auth/login",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in denied.headers


def test_errors_share_one_envelope(client: TestClient) -> None:
    missing = client.get("/api/v1/services/999")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    unknown_route = client.get("/api/v1/nope")
    assert unknown_route.json()["error"]["code"] == "not_found"
    bad_query = client.get("/api/v1/services?page=0")
    assert bad_query.status_code == 422
    assert bad_query.json()["error"]["details"][0]["loc"] == ["query", "page"]
    wrong_method = client.delete("/api/v1/services")
    assert wrong_method.status_code == 405
    assert wrong_method.json()["error"]["code"] == "method_not_allowed"


def test_request_id_is_echoed_or_generated(client: TestClient) -> None:
    echoed = client.get("/health/live", headers={"X-Request-ID": "abc-123"})
    assert echoed.headers["X-Request-ID"] == "abc-123"
    replaced = client.get("/health/live", headers={"X-Request-ID": "bad id\nwith newline"})
    assert replaced.headers["X-Request-ID"] != "bad id\nwith newline"
    assert len(replaced.headers["X-Request-ID"]) == 32


def test_openapi_documents_the_api(client: TestClient) -> None:
    schema = client.get("/api/openapi.json").json()
    assert schema["info"]["title"] == "HomeCrew API"
    assert "/api/v1/bookings/{booking_id}/transitions" in schema["paths"]
    assert "ErrorResponse" in schema["components"]["schemas"]
    assert client.get("/api/docs").status_code == 200


def test_oversized_json_body_is_refused(client: TestClient) -> None:
    body = b'{"email": "' + b"a" * (2 * 1024 * 1024) + b'"}'
    declared = client.post(
        "/api/v1/auth/login", content=body, headers={"Content-Type": "application/json"}
    )
    # Without a Content-Length header the limit is checked while the body streams in.
    streamed = client.post(
        "/api/v1/auth/login",
        content=iter([body[: len(body) // 2], body[len(body) // 2 :]]),
        headers={"Content-Type": "application/json"},
    )
    for response in (declared, streamed):
        assert response.status_code == 413
        error = response.json()["error"]
        assert error["code"] == "content_too_large"
        assert error["request_id"] == response.headers["X-Request-ID"]


def test_production_settings_refuse_unsafe_defaults() -> None:
    import pytest
    from pydantic import SecretStr, ValidationError

    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(environment="production", jwt_secret=SecretStr("short"), payment_provider="stripe")
    with pytest.raises(ValidationError, match="fake"):
        Settings(environment="production", jwt_secret=SecretStr("x" * 40))
