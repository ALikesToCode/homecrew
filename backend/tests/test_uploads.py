from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from homecrew.config import Settings
from homecrew.main import create_app
from homecrew.models import ProfessionalProfile, Role, VerificationStatus
from tests.helpers import Actor

PDF = b"%PDF-1.7\n" + b"0" * 2048
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 128


def test_upload_is_stored_outside_the_web_root(
    client: TestClient, settings: Settings, make_user: Callable[..., Actor]
) -> None:
    pro = make_user(Role.PROFESSIONAL, verified=False)
    response = client.post(
        "/api/v1/me/documents",
        files={"file": ("../../etc/My ID?.pdf", PDF, "image/png")},
        data={"kind": "id_proof"},
        headers=pro.headers,
    )
    assert response.status_code == 201, response.text
    doc = response.json()
    # The type comes from the bytes, not from what the client claimed.
    assert doc["content_type"] == "application/pdf"
    assert doc["original_name"] == "My ID.pdf"
    stored = list(Path(settings.upload_dir).iterdir())
    assert len(stored) == 1
    assert stored[0].suffix == ".pdf"
    assert stored[0].read_bytes() == PDF
    assert stored[0].stat().st_mode & 0o077 == 0  # owner-only permissions


def test_wrong_type_and_empty_files_are_refused(
    client: TestClient, make_user: Callable[..., Actor]
) -> None:
    pro = make_user(Role.PROFESSIONAL, verified=False)
    script = client.post(
        "/api/v1/me/documents",
        files={"file": ("id.pdf", b"<script>alert(1)</script>", "application/pdf")},
        data={"kind": "id_proof"},
        headers=pro.headers,
    )
    assert script.status_code == 415
    assert script.json()["error"]["code"] == "unsupported_file_type"
    empty = client.post(
        "/api/v1/me/documents",
        files={"file": ("id.pdf", b"", "application/pdf")},
        data={"kind": "id_proof"},
        headers=pro.headers,
    )
    assert empty.status_code == 422
    bad_kind = client.post(
        "/api/v1/me/documents",
        files={"file": ("id.pdf", PDF, "application/pdf")},
        data={"kind": "selfie"},
        headers=pro.headers,
    )
    assert bad_kind.status_code == 422


def test_size_limit(settings: Settings, make_user: Callable[..., Actor], tmp_path: Path) -> None:
    small = settings.model_copy(update={"max_upload_bytes": 1024})
    with TestClient(create_app(small)) as client:
        pro = make_user(Role.PROFESSIONAL, verified=False)
        response = client.post(
            "/api/v1/me/documents",
            files={"file": ("big.pdf", PDF, "application/pdf")},
            data={"kind": "certificate"},
            headers=pro.headers,
        )
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "file_too_large"
    leftovers = list(Path(small.upload_dir).iterdir()) if Path(small.upload_dir).exists() else []
    assert leftovers == []


def test_upload_body_limit(client: TestClient, make_user: Callable[..., Actor]) -> None:
    pro = make_user(Role.PROFESSIONAL, verified=False)

    def upload(size: int) -> dict[str, str]:
        response = client.post(
            "/api/v1/me/documents",
            files={"file": ("big.pdf", PDF + b"0" * size, "application/pdf")},
            data={"kind": "certificate"},
            headers=pro.headers,
        )
        assert response.status_code == 413
        error: dict[str, str] = response.json()["error"]
        return error

    # Over the 1 MB default for other routes, so this shows the upload route's own limit.
    assert upload(6 * 1024 * 1024)["code"] == "file_too_large"
    assert upload(11 * 1024 * 1024)["code"] == "content_too_large"


def test_only_customers_and_strangers_are_kept_out(
    client: TestClient, make_user: Callable[..., Actor]
) -> None:
    pro = make_user(Role.PROFESSIONAL, verified=False)
    other = make_user(Role.PROFESSIONAL)
    admin = make_user(Role.ADMIN)
    customer = make_user(Role.CUSTOMER)
    doc_id = client.post(
        "/api/v1/me/documents",
        files={"file": ("photo.png", PNG, "image/png")},
        data={"kind": "certificate"},
        headers=pro.headers,
    ).json()["id"]
    url = f"/api/v1/documents/{doc_id}/file"

    own = client.get(url, headers=pro.headers)
    assert own.status_code == 200
    assert own.content == PNG
    assert own.headers["content-disposition"].startswith("attachment")
    assert own.headers["x-content-type-options"] == "nosniff"
    assert client.get(url, headers=admin.headers).status_code == 200
    assert client.get(url, headers=other.headers).status_code == 404
    assert client.get(url, headers=customer.headers).status_code == 404
    assert client.get(url).status_code == 401
    assert (
        client.post(
            "/api/v1/me/documents",
            files={"file": ("x.png", PNG, "image/png")},
            data={"kind": "other"},
            headers=customer.headers,
        ).status_code
        == 403
    )


def test_new_document_reopens_a_rejected_profile(
    client: TestClient, db: Session, make_user: Callable[..., Actor]
) -> None:
    pro = make_user(Role.PROFESSIONAL, verified=False)
    profile = db.get(ProfessionalProfile, pro.id)
    assert profile is not None
    profile.verification_status = VerificationStatus.REJECTED
    profile.rejection_reason = "Blurry"
    db.commit()
    client.post(
        "/api/v1/me/documents",
        files={"file": ("id.pdf", PDF, "application/pdf")},
        data={"kind": "id_proof"},
        headers=pro.headers,
    )
    db.refresh(profile)
    assert profile.verification_status == VerificationStatus.PENDING
    assert profile.rejection_reason is None
