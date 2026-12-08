from typing import Any

import httpx
from postgrest.exceptions import APIError
from supabase import Client, create_client

from app.core.config import get_settings


class SupabaseConfigurationError(RuntimeError):
    pass


class SupabasePersistenceError(RuntimeError):
    def __init__(
        self,
        message: str,
        error_code: str | None = None,
        error_kind: str = "database_error",
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.error_kind = error_kind


def get_supabase_client() -> Client:
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_secret_key:
        raise SupabaseConfigurationError(
            "SUPABASE_URL and SUPABASE_SECRET_KEY must be configured "
            "in apps/api/.env."
        )

    return create_client(settings.supabase_url, settings.supabase_secret_key)


def execute_supabase_query(query: Any) -> Any:
    try:
        return query.execute()
    except (APIError, httpx.HTTPError) as exc:
        error_code = getattr(exc, "code", None)
        error_kind = "database_rejected" if isinstance(exc, APIError) else "network_error"
        raise SupabasePersistenceError(
            "Supabase is unavailable or rejected the database operation.",
            error_code=error_code if isinstance(error_code, str) else None,
            error_kind=error_kind,
        ) from exc
