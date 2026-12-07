from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class VerifyRequest(BaseModel):
    rera_number: str = Field(min_length=6, max_length=32)
    state: Literal["Maharashtra"] = "Maharashtra"

    @field_validator("rera_number")
    @classmethod
    def normalize_rera_number(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not normalized or not all(
            character.isalnum() or character in "-/" for character in normalized
        ):
            raise ValueError(
                "RERA number may contain only letters, digits, '-' or '/'."
            )
        return normalized


class ProjectDetails(BaseModel):
    rera_number: str
    state: str
    project_name: str
    promoter_name: str | None
    registration_date: date | None
    completion_date: date | None
    registration_status: str


class ProviderDetails(BaseModel):
    name: str
    is_mock: bool
    source_description: str


class VerificationCheck(BaseModel):
    check_name: str
    passed: bool
    details: str


class VerificationEvidence(BaseModel):
    source_name: str
    source_url: str | None = None
    retrieved_at: datetime
    published_at: datetime | None = None
    document_path: str | None = None


class ProviderResult(BaseModel):
    project: ProjectDetails
    provider: ProviderDetails
    checks: list[VerificationCheck]
    evidence: list[VerificationEvidence] = Field(default_factory=list)


class VerificationResponse(BaseModel):
    verification_run_id: str
    status: Literal["mock_data", "completed"]
    project: ProjectDetails
    provider: ProviderDetails
    checks: list[VerificationCheck]
    evidence: list[VerificationEvidence]
    verified_at: datetime
    saved: bool = True
    official_source_url: str = (
        "https://www.maharera.maharashtra.gov.in/projects-search-result"
    )
