from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.supabase import (
    SupabaseConfigurationError,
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

    def upsert(self, record: dict[str, object], **kwargs: object) -> "FakeTable":
        self.records.append(record)
        return self

    def insert(self, records: object) -> "FakeTable":
        if isinstance(records, list):
            self.records.extend(records)
        elif isinstance(records, dict):
            self.records.append(records)
        return self

    def select(self, fields: str) -> "FakeTable":
        return self

    def limit(self, count: int) -> "FakeTable":
        return self

    def execute(self) -> SimpleNamespace:
        if self.name == "rera_projects":
            data = [{"id": "project-id"}]
        elif self.name == "verification_runs":
            data = [{"id": "run-id"}]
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
    assert result.verification_run_id == "run-id"
    assert database.table("rera_projects").records[0]["provider_is_mock"] is True
    assert len(database.table("verification_runs").records) == 1
    assert len(database.table("verification_checks").records) == 2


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
                "reg_no": "P52100012345",
                "name": "Example Tower",
                "promoter": "Example Developments",
                "status": "Ongoing",
                "registered_on": "2024-01-15",
                "completion_date": "2027-12-31",
                "url": "https://indiapropertyregister.com/rera/project/example",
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
    assert result.provider.is_mock is False
    assert result.checks[1].passed is False
    assert result.evidence[0].source_url == (
        "https://indiapropertyregister.com/rera/project/example"
    )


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
    assert database.tables == {}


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


def test_verification_endpoint_rejects_invalid_input() -> None:
    response = TestClient(app).post(
        "/api/v1/rera/verify",
        json={"rera_number": "P52100!!", "state": "Maharashtra"},
    )

    assert response.status_code == 422
