from abc import ABC, abstractmethod
from typing import Literal

from pydantic import BaseModel

VerificationOutcome = Literal[
    "verified",
    "rejected",
    "pending_provider",
    "pending_manual_review",
    "provider_not_configured",
    "failed",
]


class KycProviderResult(BaseModel):
    status: VerificationOutcome
    provider_name: str
    provider_reference: str | None = None
    sanitized_response: dict[str, object]
    failure_reason: str | None = None


class AadhaarVerificationProvider(ABC):
    @abstractmethod
    def verify(self, document_path: str) -> KycProviderResult:
        raise NotImplementedError


class PanVerificationProvider(ABC):
    @abstractmethod
    def verify(self, document_path: str) -> KycProviderResult:
        raise NotImplementedError


class PhotoVerificationProvider(ABC):
    @abstractmethod
    def verify(self, document_path: str) -> KycProviderResult:
        raise NotImplementedError


class AadhaarProviderNotConfigured(AadhaarVerificationProvider):
    def verify(self, document_path: str) -> KycProviderResult:
        return KycProviderResult(
            status="provider_not_configured",
            provider_name="aadhaar-unconfigured",
            sanitized_response={},
            failure_reason="Aadhaar verification is currently on hold.",
        )


class PanProviderNotConfigured(PanVerificationProvider):
    def verify(self, document_path: str) -> KycProviderResult:
        return KycProviderResult(
            status="provider_not_configured",
            provider_name="pan-unconfigured",
            sanitized_response={},
            failure_reason=(
                "No authorized PAN verification provider is configured. "
                "PAN format validation is not government verification."
            ),
        )


class PhotoManualReviewProvider(PhotoVerificationProvider):
    def verify(self, document_path: str) -> KycProviderResult:
        return KycProviderResult(
            status="pending_manual_review",
            provider_name="manual-photo-review",
            sanitized_response={"review_required": True},
        )
