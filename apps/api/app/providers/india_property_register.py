from datetime import UTC, datetime
from urllib.parse import urlparse

import httpx
from pydantic import ValidationError

from app.providers.base import (
    ReraProvider,
    ReraProviderError,
    ReraProviderResponseError,
    ReraProviderTimeoutError,
    ReraRecordNotFoundError,
)
from app.schemas.rera import (
    ProjectDetails,
    ProviderDetails,
    ProviderResult,
    VerificationCheck,
    VerificationEvidence,
)

API_URL = "https://indiapropertyregister.com/api/v1/rera/project"
STATE_CODE_MAHARASHTRA = 27
SOURCE_DOMAIN = "indiapropertyregister.com"


def _source_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    if parsed.scheme != "https" or parsed.hostname != SOURCE_DOMAIN:
        return None
    return value


def _required_string(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ReraProviderResponseError(
            f"The provider response did not contain a valid {key}."
        )
    return value.strip()


def _optional_string(payload: dict[str, object], key: str) -> str | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ReraProviderResponseError(
            f"The provider response contained an invalid {key}."
        )
    return value.strip() or None


class IndiaPropertyRegisterProvider(ReraProvider):
    name = "india-property-register"
    source_description = (
        "Independent commercial data provider; not a government service. "
        "Confirm the current registration on the official MahaRERA register."
    )

    def __init__(self, api_key: str, timeout_seconds: float = 8) -> None:
        self._api_key = api_key
        self._timeout_seconds = timeout_seconds

    def fetch_project(self, rera_number: str, state: str) -> ProviderResult:
        try:
            response = httpx.get(
                API_URL,
                params={"state": STATE_CODE_MAHARASHTRA, "reg_no": rera_number},
                headers={"Authorization": f"Bearer {self._api_key}"},
                timeout=self._timeout_seconds,
            )
        except httpx.TimeoutException as exc:
            raise ReraProviderTimeoutError(
                "The configured RERA data provider timed out."
            ) from exc
        except httpx.HTTPError as exc:
            raise ReraProviderError(
                "The configured RERA data provider could not be reached."
            ) from exc

        if response.status_code == 404:
            raise ReraRecordNotFoundError(
                "The provider has no record for this number. This does not prove "
                "that no official MahaRERA record exists; check the official register."
            )
        if response.status_code in {401, 403, 402, 429}:
            raise ReraProviderError(
                "The configured RERA data provider refused the request. Check "
                "the API key, account balance, and provider limits."
            )
        if response.status_code != 200:
            raise ReraProviderError(
                "The configured RERA data provider returned an unsuccessful response."
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise ReraProviderResponseError(
                "The configured RERA data provider returned invalid JSON."
            ) from exc
        if not isinstance(payload, dict):
            raise ReraProviderResponseError(
                "The configured RERA data provider returned an invalid record."
            )

        provider_number = _required_string(payload, "reg_no")
        project_name = _required_string(payload, "name")
        promoter_name = _optional_string(payload, "promoter")
        registration_status = _optional_string(payload, "status") or "unknown"
        source_url = _source_url(payload.get("url"))

        try:
            project = ProjectDetails(
                rera_number=provider_number,
                state=state,
                project_name=project_name,
                promoter_name=promoter_name,
                registration_date=payload.get("registered_on"),
                completion_date=payload.get("completion_date"),
                registration_status=registration_status,
            )
        except ValidationError as exc:
            raise ReraProviderResponseError(
                "The configured RERA data provider returned invalid project fields."
            ) from exc

        retrieved_at = datetime.now(UTC)
        return ProviderResult(
            project=project,
            provider=ProviderDetails(
                name=self.name,
                is_mock=False,
                source_description=self.source_description,
            ),
            checks=[
                VerificationCheck(
                    check_name="registration_number_matches_request",
                    passed=True,
                    details="The provider record matches the requested registration number.",
                ),
                VerificationCheck(
                    check_name="official_maharera_confirmation",
                    passed=False,
                    details=(
                        "This third-party result is not an official MahaRERA "
                        "confirmation. Check the linked government register."
                    ),
                ),
            ],
            evidence=[
                VerificationEvidence(
                    source_name="India Property Register (independent provider)",
                    source_url=source_url,
                    retrieved_at=retrieved_at,
                )
            ],
        )
