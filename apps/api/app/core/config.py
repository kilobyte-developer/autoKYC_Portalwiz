from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIRECTORY = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=API_DIRECTORY / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["development", "test", "production"] = "development"
    rera_provider: Literal["manual", "india_property_register", "mock"] = "manual"
    india_property_register_api_key: SecretStr | None = None
    rera_provider_timeout_seconds: float = Field(default=8, gt=0, le=30)
    supabase_url: str | None = None
    supabase_secret_key: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
