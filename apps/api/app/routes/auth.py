import hmac
import time
from collections import defaultdict, deque
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.core.auth import SESSION_COOKIE, AdminDependency, issue_admin_session
from app.core.config import get_settings
from app.schemas.kyc import AdminLoginRequest

router = APIRouter(prefix="/api/v1/auth", tags=["administrator authentication"])
LOGIN_WINDOW_SECONDS = 60
LOGIN_MAX_ATTEMPTS = 8
_login_attempts: dict[str, deque[float]] = defaultdict(deque)


def _configured_credentials() -> tuple[str, str, str]:
    settings = get_settings()
    password = (
        settings.kyc_admin_password.get_secret_value()
        if settings.kyc_admin_password
        else ""
    )
    secret = (
        settings.kyc_session_secret.get_secret_value()
        if settings.kyc_session_secret
        else ""
    )
    email = (settings.kyc_admin_email or "").strip().lower()
    if not email or len(password) < 12 or len(secret) < 32:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Administrator login is not configured. Set KYC_ADMIN_EMAIL, "
                "a KYC_ADMIN_PASSWORD of at least 12 characters, and a "
                "KYC_SESSION_SECRET of at least 32 characters in apps/api/.env."
            ),
        )
    return email, password, secret


@router.post("/login")
def login(payload: AdminLoginRequest, request: Request, response: Response) -> dict[str, str]:
    now = time.monotonic()
    client_ip = request.client.host if request.client else "unknown"
    attempts = _login_attempts[client_ip]
    while attempts and now - attempts[0] > LOGIN_WINDOW_SECONDS:
        attempts.popleft()
    if len(attempts) >= LOGIN_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Try again in one minute.",
        )
    attempts.append(now)

    email, password, secret = _configured_credentials()
    valid = hmac.compare_digest(payload.email, email) and hmac.compare_digest(
        payload.password,
        password,
    )
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid administrator credentials.",
        )

    settings = get_settings()
    token = issue_admin_session(
        email,
        secret,
        int(timedelta(hours=settings.kyc_session_hours).total_seconds()),
    )
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=int(timedelta(hours=settings.kyc_session_hours).total_seconds()),
        httponly=True,
        secure=settings.app_env == "production",
        samesite="strict",
        path="/api/v1",
    )
    _login_attempts.pop(client_ip, None)
    return {"email": email, "role": "admin"}


@router.get("/me")
def current_admin(admin: AdminDependency) -> dict[str, str]:
    return {"email": admin.email, "role": admin.role}


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, admin: AdminDependency) -> None:
    del admin
    response.delete_cookie(
        key=SESSION_COOKIE,
        httponly=True,
        secure=get_settings().app_env == "production",
        samesite="strict",
        path="/api/v1",
    )
