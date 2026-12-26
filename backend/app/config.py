from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    supabase_url: str = ""
    supabase_service_role_key: str = ""
    credentials_encryption_key: str = ""
    default_ru_budget: float = 10.0
    frontend_url: str = "http://localhost:5173"
    cors_origins: str = ""
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"

    @property
    def normalized_supabase_url(self) -> str:
        return self.supabase_url.strip().rstrip("/")

    @property
    def supabase_configured(self) -> bool:
        return bool(
            self.normalized_supabase_url and self.supabase_service_role_key.strip()
        )

    @property
    def encryption_configured(self) -> bool:
        return bool(self.credentials_encryption_key.strip())

    @property
    def normalized_frontend_url(self) -> str:
        return self.frontend_url.strip().rstrip("/")

    @property
    def allowed_origins(self) -> list[str]:
        origins: list[str] = []
        if self.normalized_frontend_url:
            origins.append(self.normalized_frontend_url)
        if self.cors_origins:
            for item in self.cors_origins.split(","):
                cleaned = item.strip().rstrip("/")
                if cleaned and cleaned not in origins:
                    origins.append(cleaned)
        return origins


@lru_cache
def get_settings() -> Settings:
    return Settings()
