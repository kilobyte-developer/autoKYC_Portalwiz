from datetime import UTC, datetime
from typing import Any

from supabase import Client

from app.core.supabase import (
    SupabasePersistenceError,
    execute_supabase_query,
)
from app.providers.base import ReraProvider, ReraProviderMismatchError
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
    result: ProviderResult = provider.fetch_project(
        request.rera_number,
        request.state,
    )
    if result.project.rera_number.strip().upper() != request.rera_number:
        raise ReraProviderMismatchError(
            "The provider returned a different registration number. No result "
            "was saved; check the official MahaRERA register."
        )

    verified_at = datetime.now(UTC)
    project_payload = result.project.model_dump(mode="json")
    project_payload.update(
        {
            "provider_name": result.provider.name,
            "provider_is_mock": result.provider.is_mock,
        }
    )

    project_response = execute_supabase_query(
        supabase.table("rera_projects")
        .upsert(project_payload, on_conflict="rera_number")
        .select("id")
    )
    project_id = _returned_id(project_response, "project")

    run_response = execute_supabase_query(
        supabase.table("verification_runs")
        .insert(
            {
                "project_id": project_id,
                "rera_number": request.rera_number,
                "provider_name": result.provider.name,
                "is_mock": result.provider.is_mock,
                "status": "mock_data" if result.provider.is_mock else "completed",
                "verified_at": verified_at.isoformat(),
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

    return VerificationResponse(
        verification_run_id=run_id,
        status="mock_data" if result.provider.is_mock else "completed",
        project=result.project,
        provider=result.provider,
        checks=result.checks,
        evidence=result.evidence,
        verified_at=verified_at,
        official_source_url=(
            "https://www.maharera.maharashtra.gov.in/projects-search-result"
        ),
    )
