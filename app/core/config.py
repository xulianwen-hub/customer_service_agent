from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEVELOPMENT_PRINCIPAL_SIGNING_SECRET = (
    "shopcare-development-only-signing-secret-not-for-production"
)


def normalize_database_url(url: str) -> str:
    """Use the installed psycopg driver for provider-style PostgreSQL URLs."""
    normalized = url.strip()
    if normalized.startswith("postgres://"):
        return "postgresql+psycopg://" + normalized[len("postgres://") :]
    if normalized.startswith("postgresql://"):
        return "postgresql+psycopg://" + normalized[len("postgresql://") :]
    return normalized


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    database_url: str = (
        f"sqlite:///{(PROJECT_ROOT / 'data' / 'shopcare.db').as_posix()}"
    )
    checkpoint_database_path: Path = PROJECT_ROOT / "data" / "checkpoints.db"

    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"
    payment_callback_secret: str = ""
    outbox_poll_interval_seconds: float = 0.5

    app_env: Literal["development", "production"] = "development"
    auth_mode: Literal["local", "signed"] = "signed"
    principal_signing_secret: str = ""
    access_token_ttl_seconds: int = 900
    refresh_token_ttl_days: int = 7
    refresh_cookie_secure: bool = False
    demo_mode: bool = False
    local_tenant_id: str = "demo"
    user_rate_limit: int = 60
    operator_rate_limit: int = 180
    auth_rate_limit: int = 30
    rate_limit_window_seconds: int = 60

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url_value(cls, value: object) -> object:
        if isinstance(value, str):
            return normalize_database_url(value)
        return value

    @property
    def refresh_token_ttl_seconds(self) -> int:
        return self.refresh_token_ttl_days * 24 * 60 * 60

    def resolved_principal_signing_secret(self) -> str:
        """Return the configured secret, with a development-only fallback."""
        secret = self.principal_signing_secret.strip()
        if not secret:
            if self.app_env == "production":
                raise RuntimeError("PRINCIPAL_SIGNING_SECRET is required in production")
            return DEVELOPMENT_PRINCIPAL_SIGNING_SECRET
        if self.app_env == "production":
            if secret == DEVELOPMENT_PRINCIPAL_SIGNING_SECRET:
                raise RuntimeError(
                    "PRINCIPAL_SIGNING_SECRET must not use the development default"
                )
            if len(secret) < 32:
                raise RuntimeError(
                    "PRINCIPAL_SIGNING_SECRET must be at least 32 characters in production"
                )
        return secret

    def validate_runtime_security(self) -> None:
        """Refuse to start with an insecure production configuration."""
        if self.app_env != "production":
            return
        if self.auth_mode != "signed":
            raise RuntimeError("Production requires AUTH_MODE=signed")
        self.resolved_principal_signing_secret()
        if not self.refresh_cookie_secure:
            raise RuntimeError("Production requires REFRESH_COOKIE_SECURE=true")


settings = Settings()
