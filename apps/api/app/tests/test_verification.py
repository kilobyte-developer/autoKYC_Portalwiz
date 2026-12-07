from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.supabase import (
    SupabaseConfigurationError,
    SupabasePersistenceError,
    execute_supabase_query,
    get_supabase_client,
)
from app.main import app
from app.providers.base import (
    MAHARERA_SEARCH_URL,
    ReraProvider,
    ReraProviderError,
    ReraProviderMismatchError,
)
from app.providers.factory import (
    create_rera_provider,
)
from app.providers.india_property_register import (
    API_URL,
    IndiaPropertyRegisterProvider,
)
from app.providers.mock import MockReraProvider
from app.routes import rera as rera_routes
from app.schemas.rera import ProviderResult, VerifyRequest
from app.services.verification import verify_rera


class FakeTable:
    def __init__(self, name: str) -> None:
        self.name = name
        self.records: list[dict[str, object]] = []
        self._last_insert: dict[str, object] | None = None
        self._history_query = False
        self.filters: list[tuple[str, object]] = []

    def upsert(self, record: dict[str, object], **kwargs: object) -> "FakeTable":
        identity = (record.get("state_lgd"), record.get("rera_number", "").upper())
        existing_index = next(
            (
                index
                for index, existing in enumerate(self.records)
                if (
                    existing.get("state_lgd"),
                    str(existing.get("rera_number", "")).upper(),
                )
                == identity
            ),
            None,
        )
        stored = {**record, "id": "project-id"}
        if existing_index is None:
            self.records.append(stored)
        else:
            self.records[existing_index] = stored
        return self

    def insert(self, records: object) -> "FakeTable":
        if isinstance(records, list):
            inserted = [
                {**record, "id": f"run-id-{len(self.records) + index}"}
                for index, record in enumerate(records)
                if isinstance(record, dict)
            ]
            self.records.extend(inserted)
            self._last_insert = inserted[-1] if inserted else None
        elif isinstance(records, dict):
            self._last_insert = {
                **records,
                "id": f"run-id-{len(self.records)}",
            }
            self.records.append(self._last_insert)
        return self

    def select(self, fields: str) -> "FakeTable":
        self._history_query = False
        return self

    def limit(self, count: int) -> "FakeTable":
        return self

    def eq(self, field: str, value: object) -> "FakeTable":
        self._history_query = True
        self.filters.append((field, value))
        return self

    def order(self, field: str, *, desc: bool = False) -> "FakeTable":
        return self

    def execute(self) -> SimpleNamespace:
        if self.name == "rera_projects":
            data = [{"id": "project-id"}]
        elif self.name == "verification_runs" and not self._history_query:
            data = [self._last_insert] if self._last_insert else []
        else:
            data = self.records
        return SimpleNamespace(data=data)


class FakeSupabase:
    def __init__(self) -> None:
        self.tables: dict[str, FakeTable] = {}

    def table(self, name: str) -> FakeTable:
        return self.tables.setdefault(name, FakeTable(name))


def test_health_endpoint() -> None:
    response = TestClient(app).get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_rera_number_is_normalized_and_rejects_invalid_characters() -> None:
    request = VerifyRequest(rera_number=" p52100012345 ")

    assert request.rera_number == "P52100012345"
    with pytest.raises(ValueError):
        VerifyRequest(rera_number="P52100!!")


def test_mock_provider_returns_explicitly_fictional_data() -> None:
    result = MockReraProvider().fetch_project("P52100012345", "Maharashtra")

    assert result.provider.is_mock is True
    assert "not a government record" in result.provider.source_description
    assert result.project.registration_status == "fictional"
    assert result.project.registration_date == date(2024, 1, 15)
    assert result.evidence == []


def test_verification_service_saves_project_run_and_checks() -> None:
    database = FakeSupabase()
    result = verify_rera(
        VerifyRequest(rera_number="P52100012345"),
        database,  # type: ignore[arg-type]
        MockReraProvider(),
    )

    assert result.saved is True
    assert result.status == "mock_data"
    assert result.verification_run_id.startswith("run-id-")
    assert database.table("rera_projects").records[0]["provider_is_mock"] is True
    assert len(database.table("verification_runs").records) == 1
    assert len(database.table("verification_checks").records) == 2
    assert result.verification_history[0]["provider_name"] == "mock-fixture"
    assert database.table("verification_runs").filters == [
        ("state_lgd", 27),
        ("rera_number", "P52100012345"),
    ]


def test_default_provider_refuses_to_substitute_mock_data() -> None:
    from app.core.config import Settings

    with pytest.raises(ReraProviderError) as error:
        create_rera_provider(Settings(_env_file=None))
    assert error.value.official_source_url == MAHARERA_SEARCH_URL
    assert error.value.code == "source_unavailable"
    assert "no mock result was substituted" in str(error.value)


def test_mock_provider_is_selected_only_outside_production() -> None:
    from app.core.config import Settings

    provider = create_rera_provider(
        Settings(
            _env_file=None,
            app_env="development",
            rera_provider="mock",
        )
    )
    assert isinstance(provider, MockReraProvider)

    with pytest.raises(ReraProviderError, match="disabled when APP_ENV=production"):
        create_rera_provider(
            Settings(
                _env_file=None,
                app_env="production",
                rera_provider="mock",
            )
        )


def test_india_property_register_provider_requires_server_key() -> None:
    from app.core.config import Settings

    with pytest.raises(ReraProviderError, match="API key is not configured"):
        create_rera_provider(
            Settings(_env_file=None, rera_provider="india_property_register")
        )


def test_india_property_register_provider_maps_documented_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    def fake_get(
        url: str,
        *,
        params: dict[str, object],
        headers: dict[str, str],
        timeout: float,
    ) -> httpx.Response:
        assert url == API_URL
        assert params == {"state": 27, "reg_no": "P52100012345"}
        assert headers == {"Authorization": "Bearer test-key"}
        assert timeout == 8
        return httpx.Response(
            200,
            json={
                "id": "27:P52100012345",
                "reg_no": "P52100012345",
                "name": "Example Tower",
                "authority": "MahaRERA",
                "type": "Residential",
                "promoter": "Example Developments",
                "status": "Ongoing",
                "registered_on": "2024-01-15",
                "start_date": "2024-03-01",
                "completion_date": "2027-12-31",
                "revised_completion": "2028-03-31",
                "address": "Example Road",
                "locality": "Thane",
                "pincode": "400601",
                "district": {"lgd": 565, "name": "Thane"},
                "state": {"lgd": 27, "name": "Maharashtra"},
                "town": {
                    "code": "thane",
                    "name": "Thane",
                    "basis": "point",
                    "url": "https://indiapropertyregister.com/city/thane",
                    "future_town_field": "retained",
                },
                "village": None,
                "survey_numbers": "Survey No. 42",
                "units": 120,
                "area_sqm": 6000.5,
                "unit_inventory": [
                    {
                        "kind": "flat",
                        "type": "2 BHK",
                        "units": 120,
                        "booked": 64,
                        "amin": 58,
                        "amax": 66,
                        "source_extra": "retained",
                    }
                ],
                "court_cases": [
                    {
                        "cnr": "TEST-CNR",
                        "court": "Documented example court",
                        "status": "PENDING",
                        "party_role": "respondent",
                        "match": "close",
                        "extra_case_field": "retained",
                    }
                ],
                "other": {
                    "filing": {"approval_code": "TEST-123"},
                    "future_unknown": {"items": [None, "preserved"]},
                },
                "read_on": "2026-12-01",
                "url": "https://indiapropertyregister.com/rera/project/example",
                "note": "Documented source note",
                "future_root_field": {"kept": True},
            },
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(
        "app.providers.india_property_register.httpx.get",
        fake_get,
    )
    result = IndiaPropertyRegisterProvider("test-key").fetch_project(
        "P52100012345",
        "Maharashtra",
    )

    assert result.project.project_name == "Example Tower"
    assert result.project.promoter_name == "Example Developments"
    assert result.project.provider_project_id == "27:P52100012345"
    assert result.project.state_metadata.lgd == 27
    assert result.project.district.name == "Thane"
    assert result.project.town.model_extra["future_town_field"] == "retained"
    assert result.project.unit_inventory[0].model_extra["source_extra"] == "retained"
    assert result.project.court_cases[0].model_extra["extra_case_field"] == "retained"
    assert result.project.other["future_unknown"]["items"][1] == "preserved"
    assert result.raw_provider_response["future_root_field"] == {"kept": True}
    assert result.project.source.note == "Documented source note"
    assert result.source_read_at is not None
    assert result.provider.is_mock is False
    assert result.checks[1].passed is False
    assert result.evidence[0].source_url == (
        "https://indiapropertyregister.com/rera/project/example"
    )

    class CapturedResponseProvider(ReraProvider):
        name = "india-property-register"

        def fetch_project(self, rera_number: str, state: str) -> ProviderResult:
            return result

    database = FakeSupabase()
    persisted = verify_rera(
        VerifyRequest(rera_number="P52100012345"),
        database,  # type: ignore[arg-type]
        CapturedResponseProvider(),
    )
    saved_project = database.table("rera_projects").records[0]
    saved_run = database.table("verification_runs").records[0]
    assert saved_project["state_lgd"] == 27
    assert saved_project["other_data"] == result.project.other
    assert saved_project["raw_provider_response"] == result.raw_provider_response
    assert (
        saved_project["unit_inventory"]
        == result.project.model_dump(mode="json")["unit_inventory"]
    )
    assert (
        saved_project["court_cases"]
        == result.project.model_dump(mode="json")["court_cases"]
    )
    assert saved_run["raw_provider_response"] == result.raw_provider_response
    assert persisted.raw_provider_response == result.raw_provider_response


def test_india_property_register_partial_record_preserves_nulls_and_missing_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    def fake_get(url: str, **kwargs: object) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "reg_no": "P52100012345",
                "name": "Partial Project",
                "promoter": None,
                "status": None,
                "completion_date": None,
                "unit_inventory": None,
                "other": {"nested_unknown": {"value": 7}},
                "district": {"lgd": 565, "name": "Thane"},
                "state": {"lgd": 27, "name": "Maharashtra"},
                "url": None,
                "read_on": None,
            },
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(
        "app.providers.india_property_register.httpx.get",
        fake_get,
    )
    result = IndiaPropertyRegisterProvider("test-key").fetch_project(
        "P52100012345",
        "Maharashtra",
    )

    assert result.project.completion_date is None
    assert result.project.registration_status == "unknown"
    assert result.project.unit_inventory is None
    assert result.project.promoter_name is None
    assert result.project.source.read_on is None
    assert result.project.other == {"nested_unknown": {"value": 7}}


def test_india_property_register_not_found_is_not_official_nonexistence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    def fake_get(url: str, **kwargs: object) -> httpx.Response:
        return httpx.Response(
            404,
            json={"error": "not_found"},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(
        "app.providers.india_property_register.httpx.get",
        fake_get,
    )
    with pytest.raises(ReraProviderError, match="does not prove"):
        IndiaPropertyRegisterProvider("test-key").fetch_project(
            "P52100012345",
            "Maharashtra",
        )


def test_mismatched_provider_number_is_not_persisted() -> None:
    class MismatchedProvider(ReraProvider):
        def fetch_project(self, rera_number: str, state: str) -> ProviderResult:
            result = MockReraProvider().fetch_project(rera_number, state)
            return result.model_copy(
                update={
                    "project": result.project.model_copy(
                        update={"rera_number": "P52100099999"}
                    )
                }
            )

    database = FakeSupabase()
    with pytest.raises(ReraProviderMismatchError):
        verify_rera(
            VerifyRequest(rera_number="P52100012345"),
            database,  # type: ignore[arg-type]
            MismatchedProvider(),
        )
    assert database.table("rera_projects").records == []
    assert (
        database.table("verification_runs").records[0]["status"]
        == "registration_number_mismatch"
    )


def test_repeated_verification_upserts_project_and_preserves_run_history() -> None:
    database = FakeSupabase()
    request = VerifyRequest(rera_number="P52100012345")
    provider = MockReraProvider()

    first = verify_rera(request, database, provider)  # type: ignore[arg-type]
    second = verify_rera(request, database, provider)  # type: ignore[arg-type]

    assert first.verification_run_id != second.verification_run_id
    assert len(database.table("rera_projects").records) == 1
    assert len(database.table("verification_runs").records) == 2
    assert len(second.verification_history) == 2


def test_provider_failure_is_recorded_as_a_run() -> None:
    class FailedProvider(ReraProvider):
        name = "test-provider"

        def fetch_project(self, rera_number: str, state: str) -> ProviderResult:
            from app.providers.base import ReraRecordNotFoundError

            raise ReraRecordNotFoundError(
                "No provider record.",
                provider_response_status=404,
                raw_provider_response={"error": "not_found"},
            )

    database = FakeSupabase()
    with pytest.raises(ReraProviderError) as error:
        verify_rera(
            VerifyRequest(rera_number="P52100012345"),
            database,  # type: ignore[arg-type]
            FailedProvider(),
        )

    assert error.value.verification_run_id
    run = database.table("verification_runs").records[0]
    assert run["status"] == "record_not_found"
    assert run["provider_response_status"] == 404
    assert run["raw_provider_response"] == {"error": "not_found"}
    assert database.table("rera_projects").records == []


def test_verification_endpoint_returns_structured_mock_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database = FakeSupabase()
    monkeypatch.setattr(rera_routes, "get_supabase_client", lambda: database)
    monkeypatch.setattr(
        rera_routes,
        "get_rera_provider",
        lambda: MockReraProvider(),
    )
    response = TestClient(app).post(
        "/api/v1/rera/verify",
        json={"rera_number": "P52100012345", "state": "Maharashtra"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["provider"]["is_mock"] is True
    assert body["project"]["registration_status"] == "fictional"
    assert body["checks"][1]["passed"] is False
    assert body["saved"] is True


def test_endpoint_reports_manual_official_lookup_when_no_provider_is_selected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import Settings

    monkeypatch.setattr(
        rera_routes,
        "get_supabase_client",
        lambda: pytest.fail("manual lookup should not require database access"),
    )
    monkeypatch.setattr(
        rera_routes,
        "get_rera_provider",
        lambda: create_rera_provider(Settings(_env_file=None)),
    )
    response = TestClient(app).post(
        "/api/v1/rera/verify",
        json={"rera_number": "P52100012345", "state": "Maharashtra"},
    )

    assert response.status_code == 503
    assert response.json()["code"] == "source_unavailable"
    assert response.json()["official_source_url"] == MAHARERA_SEARCH_URL


def test_provider_failure_endpoint_returns_persisted_run_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailedProvider(ReraProvider):
        name = "test-provider"

        def fetch_project(self, rera_number: str, state: str) -> ProviderResult:
            from app.providers.base import ReraRecordNotFoundError

            raise ReraRecordNotFoundError(
                "Provider record not found.",
                provider_response_status=404,
                raw_provider_response={"error": "not_found"},
            )

    database = FakeSupabase()
    monkeypatch.setattr(rera_routes, "get_supabase_client", lambda: database)
    monkeypatch.setattr(
        rera_routes,
        "get_rera_provider",
        lambda: FailedProvider(),
    )

    response = TestClient(app).post(
        "/api/v1/rera/verify",
        json={"rera_number": "P52100012345", "state": "Maharashtra"},
    )

    assert response.status_code == 404
    assert response.json()["verification_run_id"] == "run-id-0"
    assert (
        database.table("verification_runs").records[0]["status"] == "record_not_found"
    )


def test_database_configuration_failure_is_clear(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core import supabase as supabase_module
    from app.core.config import Settings

    monkeypatch.setattr(
        rera_routes,
        "get_rera_provider",
        lambda: MockReraProvider(),
    )
    monkeypatch.setattr(
        supabase_module,
        "get_settings",
        lambda: Settings(_env_file=None),
    )

    with pytest.raises(
        SupabaseConfigurationError,
        match="SUPABASE_URL and SUPABASE_SECRET_KEY",
    ):
        get_supabase_client()

    response = TestClient(app).get("/test-db")
    assert response.status_code == 503
    assert "SUPABASE_URL and SUPABASE_SECRET_KEY" in response.json()["detail"]

    verification_response = TestClient(app).post(
        "/api/v1/rera/verify",
        json={"rera_number": "P52100012345", "state": "Maharashtra"},
    )
    assert verification_response.status_code == 503
    assert (
        "SUPABASE_URL and SUPABASE_SECRET_KEY" in verification_response.json()["detail"]
    )


def test_supabase_schema_error_is_actionable_without_exposing_database_details() -> (
    None
):
    from postgrest.exceptions import APIError

    class FailedQuery:
        def execute(self) -> None:
            raise APIError(
                {
                    "code": "PGRST204",
                    "message": "Could not find the 'address' column of "
                    "'rera_projects' in the schema cache",
                    "details": "private table data",
                    "hint": "secret internal hint",
                }
            )

    with pytest.raises(SupabasePersistenceError) as error:
        execute_supabase_query(FailedQuery())

    assert error.value.error_code == "PGRST204"
    assert "Missing column: address." in str(error.value)
    assert "202612070003_add_ipr_project_address.sql" in str(error.value)
    assert "private table data" not in str(error.value)
    assert "secret internal hint" not in str(error.value)


def test_verification_endpoint_rejects_invalid_input() -> None:
    response = TestClient(app).post(
        "/api/v1/rera/verify",
        json={"rera_number": "P52100!!", "state": "Maharashtra"},
    )

    assert response.status_code == 422
