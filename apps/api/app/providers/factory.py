from app.core.config import Settings, get_settings
from app.providers.base import (
    ReraProvider,
    ReraProviderConfigurationError,
    ReraSourceUnavailableError,
)
from app.providers.india_property_register import IndiaPropertyRegisterProvider
from app.providers.mock import MockReraProvider


def create_rera_provider(settings: Settings) -> ReraProvider:
    if settings.rera_provider == "manual":
        raise ReraSourceUnavailableError(
            "Automatic MahaRERA lookup is not configured. Search the official "
            "MahaRERA register directly; no mock result was substituted."
        )

    if settings.rera_provider == "india_property_register":
        api_key = settings.india_property_register_api_key
        if api_key is None or not api_key.get_secret_value().strip():
            raise ReraProviderConfigurationError(
                "The India Property Register provider is selected but its API "
                "key is not configured."
            )
        return IndiaPropertyRegisterProvider(
            api_key=api_key.get_secret_value(),
            timeout_seconds=settings.rera_provider_timeout_seconds,
        )

    if settings.rera_provider == "mock":
        if settings.app_env == "production":
            raise ReraProviderConfigurationError(
                "Mock RERA data is disabled when APP_ENV=production."
            )
        return MockReraProvider()

    raise ReraProviderConfigurationError("The selected RERA provider is not available.")


def get_rera_provider() -> ReraProvider:
    return create_rera_provider(get_settings())
