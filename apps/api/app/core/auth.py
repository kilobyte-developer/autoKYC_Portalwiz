import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from app.core.config import get_settings

SESSION_COOKIE = "rera_admin_session"


@dataclass(frozen=True)
class AdminPrincipal:
    email: str
    role: str = "admin"


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def issue_admin_session(email: str, secret: str, lifetime_seconds: int) -> str:
    payload = _b64encode(
        json.dumps(
            {"sub": email, "role": "admin", "exp": int(time.time()) + lifetime_seconds},
            separators=(",", ":"),
        ).encode("utf-8")
    )
    signature = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
    return f"{payload}.{_b64encode(signature)}"


def verify_admin_session(token: str, secret: str) -> AdminPrincipal | None:
    try:
        payload_part, signature_part = token.split(".", maxsplit=1)
        expected = hmac.new(
            secret.encode(),
            payload_part.encode(),
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(expected, _b64decode(signature_part)):
            return None
        payload = json.loads(_b64decode(payload_part))
        if (
            payload.get("role") != "admin"
            or not isinstance(payload.get("sub"), str)
            or int(payload.get("exp", 0)) <= int(time.time())
        ):
            return None
        return AdminPrincipal(email=payload["sub"])
    except (ValueError, TypeError, json.JSONDecodeError):
        return None


def get_admin_principal(request: Request) -> AdminPrincipal:
    settings = get_settings()
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        authorization = request.headers.get("authorization", "")
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "bearer":
            token = value
    if not token or not settings.kyc_session_secret:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Administrator authentication is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    principal = verify_admin_session(
        token,
        settings.kyc_session_secret.get_secret_value(),
    )
    if principal is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Administrator session is invalid or expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if (
        request.method in {"POST", "PUT", "PATCH", "DELETE"}
        and request.cookies.get(SESSION_COOKIE)
        and request.headers.get("origin") not in settings.cors_allowed_origins
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator requests must originate from an allowed application URL.",
        )
    configured_email = (settings.kyc_admin_email or "").strip().lower()
    if principal.email.lower() != configured_email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Administrator session is no longer authorized.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return principal


AdminDependency = Annotated[AdminPrincipal, Depends(get_admin_principal)]
