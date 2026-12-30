from app.core.config import normalize_database_url


def test_postgres_provider_urls_use_the_installed_driver() -> None:
    assert normalize_database_url("postgres://user:pass@db:5432/app") == (
        "postgresql+psycopg://user:pass@db:5432/app"
    )
    assert normalize_database_url("postgresql://user:pass@db:5432/app") == (
        "postgresql+psycopg://user:pass@db:5432/app"
    )
    assert normalize_database_url("postgresql+psycopg://user:pass@db/app") == (
        "postgresql+psycopg://user:pass@db/app"
    )
    assert normalize_database_url("sqlite:///app.db") == "sqlite:///app.db"
