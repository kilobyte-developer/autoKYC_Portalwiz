from typing import Any

import httpx
from postgrest.exceptions import APIError
from supabase import Client, create_client

from app.core.config import get_settings


class SupabaseConfigurationError(RuntimeError):
    pass


class SupabasePersistenceError(RuntimeError):
    pass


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
        raise SupabasePersistenceError(
            "Supabase is unavailable or rejected the database operation."
        ) from exc
