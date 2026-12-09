import re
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
        *,
        error_code: str | None = None,
        error_kind: str = "database_error",
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.error_kind = error_kind


def _api_error_message(exc: APIError) -> str:
    if exc.code in {"PGRST204", "42703"}:
        missing_column = re.search(
            r"Could not find the ['\"]([a-zA-Z_][a-zA-Z0-9_]*)['\"] column",
            exc.message or "",
            re.IGNORECASE,
        )
        if missing_column is None:
            missing_column = re.search(
                r"column\s+(?:[a-zA-Z_][a-zA-Z0-9_]*\.)?"
                r"['\"]?([a-zA-Z_][a-zA-Z0-9_]*)",
                exc.message or "",
                re.IGNORECASE,
            )
        missing_column_note = (
            f" Missing column: {missing_column.group(1)}." if missing_column else ""
        )
        if missing_column and missing_column.group(1).lower() == "address":
            migration_instruction = (
                " Apply "
                "supabase/migrations/202612070003_add_ipr_project_address.sql "
                "in the target project, then retry."
            )
        else:
            migration_instruction = (
                " Apply the latest migration in supabase/migrations in the "
                "target project, then retry."
            )
        return (
            "Supabase schema is missing a required column."
            f"{missing_column_note}{migration_instruction}"
        )
    if exc.code in {"42P10", "23505"}:
        return (
            "Supabase rejected the project identity constraint. Confirm the "
            "latest IPR expansion migration has been applied."
        )
    if exc.code and exc.code.startswith("PGRST"):
        return (
            "Supabase rejected the database request. Confirm the required "
            "migrations are applied and the API schema cache has refreshed."
        )
    return (
        "Supabase is unavailable or rejected the database operation. Check "
        "the database connection and migration status."
    )


def get_supabase_client() -> Client:
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_secret_key:
        raise SupabaseConfigurationError(
            "SUPABASE_URL and SUPABASE_SECRET_KEY must be configured in apps/api/.env."
        )

    return create_client(settings.supabase_url, settings.supabase_secret_key)


def execute_supabase_query(query: Any) -> Any:
    try:
        return query.execute()
    except APIError as exc:
        raise SupabasePersistenceError(
            _api_error_message(exc),
            error_code=exc.code,
            error_kind="database_rejected",
        ) from exc
    except httpx.HTTPError as exc:
        raise SupabasePersistenceError(
            "Could not reach Supabase. Check the URL, network access, and "
            "database availability.",
            error_kind="network_error",
        ) from exc
