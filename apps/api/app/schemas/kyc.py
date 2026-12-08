import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
UserCategory = Literal["individual", "business", "agent", "promoter", "other"]
KycStatus = Literal[
    "not_started",
    "awaiting_documents",
    "document_uploaded",
    "in_progress",
    "processing",
    "pending_provider",
    "pending_manual_review",
    "provider_not_configured",
    "verified",
    "rejected",
    "failed",
    "expired",
    "demo_mock",
]
DocumentType = Literal["aadhaar", "pan", "photo"]
VerificationType = Literal["aadhaar", "pan", "photo"]


class AdminLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not EMAIL_PATTERN.fullmatch(normalized):
            raise ValueError("A valid email address is required.")
        return normalized


class UserCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=160)
    email: str = Field(min_length=3, max_length=254)
    phone: str = Field(min_length=7, max_length=24)
    user_category: UserCategory
    address: str | None = Field(default=None, max_length=500)

    @field_validator("full_name", "phone")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("This field must not be blank.")
        return normalized

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not EMAIL_PATTERN.fullmatch(normalized):
            raise ValueError("A valid email address is required.")
        return normalized


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=160)
    email: str | None = Field(default=None, min_length=3, max_length=254)
    phone: str | None = Field(default=None, min_length=7, max_length=24)
    user_category: UserCategory | None = None
    address: str | None = Field(default=None, max_length=500)

    @field_validator("full_name", "phone")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("This field must not be blank.")
        return normalized

    @field_validator("email")
    @classmethod
    def normalize_optional_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if not EMAIL_PATTERN.fullmatch(normalized):
            raise ValueError("A valid email address is required.")
        return normalized


class UserRecord(BaseModel):
    id: UUID
    user_code: str
    full_name: str
    email: str
    phone: str
    user_category: UserCategory
    address: str | None = None
    overall_kyc_status: str
    created_at: datetime


class UserListResponse(BaseModel):
    items: list[UserRecord]
    total: int
    page: int
    page_size: int


class ConsentRequest(BaseModel):
    verification_type: VerificationType
    consent_given: bool
    consent_version: str = Field(min_length=1, max_length=32)
    consent_confirmed: bool = False

    @model_validator(mode="after")
    def require_consent_attestation(self) -> "ConsentRequest":
        if self.consent_given and not self.consent_confirmed:
            raise ValueError("Confirm that the user explicitly provided consent.")
        return self


class ManualPhotoReview(BaseModel):
    decision: Literal["verified", "rejected"]
    reason: str = Field(min_length=5, max_length=1000)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 5:
            raise ValueError("A meaningful review reason is required.")
        return normalized


class OcrReviewRequest(BaseModel):
    reviewed_fields: dict[str, str] = Field(default_factory=dict, max_length=20)

    @field_validator("reviewed_fields")
    @classmethod
    def validate_reviewed_fields(cls, fields: dict[str, str]) -> dict[str, str]:
        for key, value in fields.items():
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", key):
                raise ValueError("OCR field names must use lowercase letters and underscores.")
            if len(value) > 500:
                raise ValueError("OCR field values must not exceed 500 characters.")
        return fields


class KycOverview(BaseModel):
    user: UserRecord
    case: dict[str, object]
    documents: list[dict[str, object]]
    attempts: list[dict[str, object]]
    consents: list[dict[str, object]]


class KycHistory(BaseModel):
    attempts: list[dict[str, object]]
    audit_logs: list[dict[str, object]]


class KycStatusResponse(BaseModel):
    status: KycStatus
    provider_name: str
    message: str


class SafeDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    document_type: DocumentType
    original_filename: str
    mime_type: str
    file_size: int
    document_status: KycStatus
    uploaded_at: datetime
    expires_at: datetime
