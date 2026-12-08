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
    kyc_admin_email: str | None = None
    kyc_admin_password: SecretStr | None = None
    kyc_session_secret: SecretStr | None = None
    kyc_session_hours: int = Field(default=4, ge=1, le=12)
    kyc_document_retention_hours: int = Field(default=24, ge=1, le=24)
    kyc_max_upload_bytes: int = Field(default=10_485_760, ge=1024, le=52_428_800)
    kyc_storage_bucket: str = "kyc-documents"
    tesseract_cmd: str | None = None
    cors_allowed_origins: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]


@lru_cache
def get_settings() -> Settings:
    return Settings()
