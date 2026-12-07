from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator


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


class SourceMetadata(BaseModel):
    model_config = ConfigDict(extra="allow")

    read_on: date | None = None
    url: str | None = None
    note: str | None = None


class LocationMetadata(BaseModel):
    model_config = ConfigDict(extra="allow")

    lgd: int | None = None
    name: str | None = None


class TownMetadata(BaseModel):
    model_config = ConfigDict(extra="allow")

    code: str | None = None
    name: str | None = None
    basis: str | None = None
    url: str | None = None


class UnitInventoryRecord(BaseModel):
    model_config = ConfigDict(extra="allow")

    kind: str | None = None
    type: str | None = None
    units: int | None = None
    booked: int | None = None
    amin: float | None = None
    amax: float | None = None


class CourtCaseRecord(BaseModel):
    model_config = ConfigDict(extra="allow")

    cnr: str | None = None
    court: str | None = None
    title: str | None = None
    status: str | None = None
    next_hearing: date | None = None
    basis: str | None = None
    party_role: str | None = None
    url: str | None = None
    match: str | None = None
    match_basis: str | None = None


class ProjectDetails(BaseModel):
    rera_number: str
    state: str
    project_name: str
    promoter_name: str | None
    registration_date: date | None
    start_date: date | None = None
    completion_date: date | None
    revised_completion_date: date | None = None
    registration_status: str
    provider_project_id: str | None = None
    authority: str | None = None
    project_type: str | None = None
    locality: str | None = None
    pincode: str | None = None
    address: str | None = None
    district: LocationMetadata | None = None
    state_metadata: LocationMetadata | None = None
    town: TownMetadata | None = None
    village: dict[str, JsonValue] | None = None
    survey_numbers: JsonValue | None = None
    units: int | None = None
    area_sqm: float | None = None
    unit_inventory: list[UnitInventoryRecord] | None = None
    court_cases: list[CourtCaseRecord] | None = None
    other: JsonValue | None = None
    source: SourceMetadata = Field(default_factory=SourceMetadata)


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
    provider_response_status: int | None = None
    retrieved_at: datetime
    source_read_at: datetime | None = None
    data_age_seconds: int | None = None
    raw_provider_response: dict[str, JsonValue]


class VerificationResponse(BaseModel):
    verification_run_id: str
    status: Literal["mock_data", "completed"]
    project: ProjectDetails
    provider: ProviderDetails
    checks: list[VerificationCheck]
    evidence: list[VerificationEvidence]
    verified_at: datetime
    retrieved_at: datetime | None = None
    provider_response_status: int | None = None
    saved: bool = True
    persistence_status: Literal["saved"] = "saved"
    raw_provider_response: dict[str, JsonValue]
    source_read_at: datetime | None = None
    data_age_seconds: int | None = None
    verification_history: list[dict[str, JsonValue]] = Field(default_factory=list)
    official_source_url: str = (
        "https://www.maharera.maharashtra.gov.in/projects-search-result"
    )
