from datetime import UTC, datetime
from typing import Any

from supabase import Client

from app.core.supabase import (
    SupabasePersistenceError,
    execute_supabase_query,
)
from app.providers.base import (
    ReraProvider,
    ReraProviderError,
    ReraProviderMismatchError,
)
from app.schemas.rera import (
    ProviderResult,
    VerificationResponse,
    VerifyRequest,
)


def _returned_id(response: Any, resource_name: str) -> str:
    if not response.data or not response.data[0].get("id"):
        raise SupabasePersistenceError(
            f"Supabase did not return an ID for the saved {resource_name}."
        )
    return str(response.data[0]["id"])


def verify_rera(
    request: VerifyRequest,
    supabase: Client,
    provider: ReraProvider,
) -> VerificationResponse:
    try:
        result: ProviderResult = provider.fetch_project(
            request.rera_number,
            request.state,
        )
        if result.project.rera_number.strip().upper() != request.rera_number:
            raise ReraProviderMismatchError(
                "The provider returned a different registration number. No result "
                "was saved; check the official MahaRERA register.",
                provider_response_status=result.provider_response_status,
                raw_provider_response=result.raw_provider_response,
            )
    except ReraProviderError as exc:
        failed_at = datetime.now(UTC)
        error_run = execute_supabase_query(
            supabase.table("verification_runs")
            .insert(
                {
                    "project_id": None,
                    "rera_number": request.rera_number,
                    "state_lgd": 27,
                    "provider_name": getattr(
                        provider, "name", provider.__class__.__name__
                    ),
                    "is_mock": False,
                    "status": exc.code,
                    "provider_response_status": exc.provider_response_status,
                    "retrieved_at": failed_at.isoformat(),
                    "verified_at": failed_at.isoformat(),
                    "provider_error": str(exc),
                    "raw_provider_response": exc.raw_provider_response,
                }
            )
            .select("id")
        )
        exc.verification_run_id = _returned_id(error_run, "verification run")
        raise

    verified_at = result.retrieved_at
    project_payload = result.project.model_dump(mode="json")
    source = project_payload.pop("source")
    project_payload["other_data"] = project_payload.pop("other")
    project_payload.update(
        {
            "state_lgd": 27,
            "provider_name": result.provider.name,
            "provider_is_mock": result.provider.is_mock,
            "source_url": source["url"],
            "source_read_at": (
                result.source_read_at.isoformat() if result.source_read_at else None
            ),
            "source_note": source["note"],
            "raw_provider_response": result.raw_provider_response,
        }
    )

    project_response = execute_supabase_query(
        supabase.table("rera_projects")
        .upsert(
            project_payload,
            on_conflict="state_lgd,normalized_rera_number",
        )
        .select("id")
    )
    project_id = _returned_id(project_response, "project")

    run_response = execute_supabase_query(
        supabase.table("verification_runs")
        .insert(
            {
                "project_id": project_id,
                "rera_number": request.rera_number,
                "state_lgd": 27,
                "provider_name": result.provider.name,
                "is_mock": result.provider.is_mock,
                "status": "mock_data" if result.provider.is_mock else "completed",
                "verified_at": verified_at.isoformat(),
                "provider_response_status": result.provider_response_status,
                "retrieved_at": result.retrieved_at.isoformat(),
                "data_age_seconds": result.data_age_seconds,
                "source_url": source["url"],
                "source_read_at": (
                    result.source_read_at.isoformat() if result.source_read_at else None
                ),
                "raw_provider_response": result.raw_provider_response,
            }
        )
        .select("id")
    )
    run_id = _returned_id(run_response, "verification run")

    checks = [check.model_dump() for check in result.checks]
    if checks:
        execute_supabase_query(
            supabase.table("verification_checks").insert(
                [
                    {
                        **check,
                        "verification_run_id": run_id,
                    }
                    for check in checks
                ]
            )
        )

    if result.evidence:
        execute_supabase_query(
            supabase.table("verification_evidence").insert(
                [
                    {
                        **evidence.model_dump(mode="json"),
                        "verification_run_id": run_id,
                    }
                    for evidence in result.evidence
                ]
            )
        )

    history_response = execute_supabase_query(
        supabase.table("verification_runs")
        .select(
            "id,provider_name,rera_number,status,verified_at,"
            "provider_response_status,retrieved_at,data_age_seconds,"
            "source_url,source_read_at,provider_error"
        )
        .eq("state_lgd", 27)
        .eq("rera_number", request.rera_number)
        .order("verified_at", desc=True)
        .limit(10)
    )

    return VerificationResponse(
        verification_run_id=run_id,
        status="mock_data" if result.provider.is_mock else "completed",
        project=result.project,
        provider=result.provider,
        checks=result.checks,
        evidence=result.evidence,
        verified_at=verified_at,
        retrieved_at=result.retrieved_at,
        provider_response_status=result.provider_response_status,
        raw_provider_response=result.raw_provider_response,
        source_read_at=result.source_read_at,
        data_age_seconds=result.data_age_seconds,
        verification_history=history_response.data or [],
        official_source_url=(
            "https://www.maharera.maharashtra.gov.in/projects-search-result"
        ),
    )
