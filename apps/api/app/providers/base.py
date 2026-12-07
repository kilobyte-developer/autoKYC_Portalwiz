from abc import ABC, abstractmethod

from app.schemas.rera import ProviderResult

MAHARERA_SEARCH_URL = "https://www.maharera.maharashtra.gov.in/projects-search-result"


class ReraProviderError(Exception):
    status_code = 503
    code = "provider_unavailable"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.official_source_url = MAHARERA_SEARCH_URL


class ReraProviderConfigurationError(ReraProviderError):
    code = "provider_not_configured"


class ReraSourceUnavailableError(ReraProviderError):
    code = "source_unavailable"


class ReraRecordNotFoundError(ReraProviderError):
    status_code = 404
    code = "record_not_found"


class ReraProviderTimeoutError(ReraProviderError):
    status_code = 504
    code = "provider_timeout"


class ReraProviderResponseError(ReraProviderError):
    status_code = 502
    code = "invalid_provider_response"


class ReraProviderMismatchError(ReraProviderError):
    status_code = 502
    code = "registration_number_mismatch"


class ReraProvider(ABC):
    @abstractmethod
    def fetch_project(self, rera_number: str, state: str) -> ProviderResult:
        raise NotImplementedError
