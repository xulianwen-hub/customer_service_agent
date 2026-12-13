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


settings = Settings()
