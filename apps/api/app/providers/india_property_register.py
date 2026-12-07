from datetime import UTC, date, datetime, time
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
    SourceMetadata,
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


def _read_timestamp(value: object) -> datetime | None:
    if value is None:
        return None
    try:
        if isinstance(value, datetime):
            return value if value.tzinfo else value.replace(tzinfo=UTC)
        if isinstance(value, date):
            return datetime.combine(value, time.min, tzinfo=UTC)
        if isinstance(value, str):
            parsed = datetime.fromisoformat(value)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except ValueError as exc:
        raise ReraProviderResponseError(
            "The provider response contained an invalid read_on value."
        ) from exc
    raise ReraProviderResponseError(
        "The provider response contained an invalid read_on value."
    )


def _error_payload(response: httpx.Response) -> dict[str, object] | None:
    try:
        payload = response.json()
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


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
                "that no official MahaRERA record exists; check the official register.",
                provider_response_status=response.status_code,
                raw_provider_response=_error_payload(response),
            )
        if response.status_code in {401, 403, 402, 429}:
            raise ReraProviderError(
                "The configured RERA data provider refused the request. Check "
                "the API key, account balance, and provider limits.",
                provider_response_status=response.status_code,
                raw_provider_response=_error_payload(response),
            )
        if response.status_code != 200:
            raise ReraProviderError(
                "The configured RERA data provider returned an unsuccessful response.",
                provider_response_status=response.status_code,
                raw_provider_response=_error_payload(response),
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise ReraProviderResponseError(
                "The configured RERA data provider returned invalid JSON.",
                provider_response_status=response.status_code,
            ) from exc
        if not isinstance(payload, dict):
            raise ReraProviderResponseError(
                "The configured RERA data provider returned an invalid record.",
                provider_response_status=response.status_code,
            )

        try:
            provider_number = _required_string(payload, "reg_no")
            project_name = _required_string(payload, "name")
            promoter_name = _optional_string(payload, "promoter")
            registration_status = _optional_string(payload, "status") or "unknown"
            source_url = _source_url(payload.get("url"))
            retrieved_at = datetime.now(UTC)
            source_read_at = _read_timestamp(payload.get("read_on"))
            data_age_seconds = (
                max(0, int((retrieved_at - source_read_at).total_seconds()))
                if source_read_at
                else None
            )
            source_state = payload.get("state")
            source_state_name = (
                source_state.get("name") if isinstance(source_state, dict) else None
            )
            project_state = (
                source_state_name
                if isinstance(source_state_name, str) and source_state_name.strip()
                else state
            )

            project = ProjectDetails(
                rera_number=provider_number,
                state=project_state,
                project_name=project_name,
                promoter_name=promoter_name,
                registration_date=payload.get("registered_on"),
                start_date=payload.get("start_date"),
                completion_date=payload.get("completion_date"),
                revised_completion_date=payload.get("revised_completion"),
                registration_status=registration_status,
                provider_project_id=_optional_string(payload, "id"),
                authority=_optional_string(payload, "authority"),
                project_type=_optional_string(payload, "type"),
                address=_optional_string(payload, "address"),
                locality=_optional_string(payload, "locality"),
                pincode=_optional_string(payload, "pincode"),
                district=payload.get("district"),
                state_metadata=(
                    payload.get("state")
                    if isinstance(payload.get("state"), dict)
                    else None
                ),
                town=payload.get("town"),
                village=payload.get("village"),
                survey_numbers=payload.get("survey_numbers"),
                units=payload.get("units"),
                area_sqm=payload.get("area_sqm"),
                unit_inventory=payload.get("unit_inventory"),
                court_cases=payload.get("court_cases"),
                other=payload.get("other"),
                source=SourceMetadata(
                    read_on=source_read_at.date() if source_read_at else None,
                    url=_optional_string(payload, "url"),
                    note=_optional_string(payload, "note"),
                ),
            )
        except ValidationError as exc:
            raise ReraProviderResponseError(
                "The configured RERA data provider returned invalid project fields.",
                provider_response_status=response.status_code,
                raw_provider_response=payload,
            ) from exc
        except ReraProviderResponseError as exc:
            exc.provider_response_status = response.status_code
            exc.raw_provider_response = payload
            raise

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
            provider_response_status=response.status_code,
            retrieved_at=retrieved_at,
            source_read_at=source_read_at,
            data_age_seconds=data_age_seconds,
            raw_provider_response=payload,
        )
