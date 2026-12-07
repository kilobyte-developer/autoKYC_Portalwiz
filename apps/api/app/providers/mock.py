from datetime import UTC, date, datetime

from app.providers.base import ReraProvider
from app.schemas.rera import (
    ProjectDetails,
    ProviderDetails,
    ProviderResult,
    VerificationCheck,
)


class MockReraProvider(ReraProvider):
    name = "mock-fixture"
    source_description = (
        "Fictional test data only; this is not a government record or official source."
    )

    def fetch_project(self, rera_number: str, state: str) -> ProviderResult:
        return ProviderResult(
            project=ProjectDetails(
                rera_number=rera_number,
                state=state,
                project_name="Sample fictional residential project",
                promoter_name="Example Promoter (fictional)",
                registration_date=date(2024, 1, 15),
                completion_date=date(2027, 12, 31),
                registration_status="fictional",
            ),
            provider=ProviderDetails(
                name=self.name,
                is_mock=True,
                source_description=self.source_description,
            ),
            checks=[
                VerificationCheck(
                    check_name="registration_number_format",
                    passed=True,
                    details="Input matches the accepted registration-number format.",
                ),
                VerificationCheck(
                    check_name="official_record_verified",
                    passed=False,
                    details="A mock provider cannot verify an official RERA record.",
                ),
            ],
            evidence=[],
            retrieved_at=datetime.now(UTC),
            raw_provider_response={},
        )
