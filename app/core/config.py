from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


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
    auth_mode: str = "local"
    principal_signing_secret: str = ""
    local_tenant_id: str = "demo"
    user_rate_limit: int = 60
    operator_rate_limit: int = 180
    rate_limit_window_seconds: int = 60


settings = Settings()
