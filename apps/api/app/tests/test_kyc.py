import io

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr

from app.core import auth as auth_core
from app.core.config import Settings
from app.core.supabase import SupabasePersistenceError, get_supabase_client
from app.main import app
from app.providers.kyc import AadhaarProviderNotConfigured, PanProviderNotConfigured
from app.routes import auth as auth_routes
from app.schemas.kyc import ConsentRequest, UserCreate
from app.services.kyc import _overall_status, _validate_document_content


def test_admin_session_expires() -> None:
    token = auth_core.issue_admin_session(
        "admin@example.test",
        "a" * 40,
        lifetime_seconds=-1,
    )

    assert auth_core.verify_admin_session(token, "a" * 40) is None


def test_admin_login_sets_http_only_session_and_logout_clears_it(
    monkeypatch,
) -> None:
    settings = Settings(
        _env_file=None,
        kyc_admin_email="admin@example.test",
        kyc_admin_password=SecretStr("temporary-admin-password"),
        kyc_session_secret=SecretStr("a" * 40),
    )
    monkeypatch.setattr(auth_routes, "get_settings", lambda: settings)
    monkeypatch.setattr(auth_core, "get_settings", lambda: settings)

    client = TestClient(app)
    login_response = client.post(
        "/api/v1/auth/login",
        json={
            "email": " ADMIN@example.test ",
            "password": "temporary-admin-password",
        },
    )

    assert login_response.status_code == 200
    cookie = login_response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert client.get("/api/v1/auth/me").json() == {
        "email": "admin@example.test",
        "role": "admin",
    }
    assert client.post("/api/v1/auth/logout").status_code == 403

    logout_response = client.post(
        "/api/v1/auth/logout",
        headers={"Origin": "http://localhost:3000"},
    )

    assert logout_response.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401


def test_kyc_routes_reject_requests_without_admin_before_database_access(
    monkeypatch,
) -> None:
    def database_must_not_be_called():
        raise AssertionError("database must not be accessed")

    monkeypatch.setitem(
        app.dependency_overrides,
        get_supabase_client,
        database_must_not_be_called,
    )

    response = TestClient(app).get("/api/v1/users")

    assert response.status_code == 401


def test_kyc_provider_placeholders_never_claim_verification() -> None:
    aadhaar_result = AadhaarProviderNotConfigured().verify("")
    pan_result = PanProviderNotConfigured().verify("private/storage/path")

    assert aadhaar_result.status == "provider_not_configured"
    assert pan_result.status == "provider_not_configured"
    assert aadhaar_result.sanitized_response == {}
    assert pan_result.sanitized_response == {}


def test_overall_kyc_status_preserves_unavailable_and_pending_states() -> None:
    assert _overall_status(["provider_not_configured", "not_started"]) == "not_started"
    assert _overall_status(["verified", "provider_not_configured"]) == "partially_verified"
    assert _overall_status(["pending_manual_review", "not_started"]) == "pending_review"


def test_upload_validation_uses_file_signature_and_image_decode() -> None:
    image = Image.new("RGB", (20, 20), "white")
    content = io.BytesIO()
    image.save(content, format="PNG")

    assert _validate_document_content(
        content.getvalue(),
        "photo",
        "portrait.png",
        1024,
    ) == "image/png"
    assert _validate_document_content(
        content.getvalue(),
        "aadhaar",
        "aadhaar.png",
        1024,
    ) == "image/png"

    with pytest.raises(HTTPException) as mismatch:
        _validate_document_content(
            content.getvalue(),
            "photo",
            "portrait.jpg",
            1024,
        )
    assert mismatch.value.status_code == 415


def test_upload_validation_rejects_corrupt_and_oversized_images() -> None:
    corrupt_png = b"\x89PNG\r\n\x1a\nnot an image"
    with pytest.raises(HTTPException) as corrupt:
        _validate_document_content(corrupt_png, "photo", "bad.png", 1024)
    assert corrupt.value.status_code == 415

    with pytest.raises(HTTPException) as oversized:
        _validate_document_content(b"x" * 1025, "photo", "large.png", 1024)
    assert oversized.value.status_code == 413


def test_user_creation_normalizes_email_and_rejects_blank_names() -> None:
    user = UserCreate(
        full_name="  Example User  ",
        email=" USER@Example.COM ",
        phone=" +91 12345678 ",
        user_category="individual",
    )

    assert user.full_name == "Example User"
    assert user.email == "user@example.com"
    assert user.phone == "+91 12345678"


def test_consent_requires_an_explicit_admin_attestation() -> None:
    with pytest.raises(ValueError, match="explicitly provided consent"):
        ConsentRequest(
            verification_type="pan",
            consent_given=True,
            consent_version="2026-12-07",
        )

    assert ConsentRequest(
        verification_type="pan",
        consent_given=True,
        consent_confirmed=True,
        consent_version="2026-12-07",
    ).consent_confirmed


def test_supabase_error_keeps_safe_diagnostic_fields() -> None:
    error = SupabasePersistenceError(
        "Supabase is unavailable or rejected the database operation.",
        error_code="42P01",
        error_kind="database_rejected",
    )

    assert error.error_code == "42P01"
    assert error.error_kind == "database_rejected"
