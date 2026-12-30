import sqlite3
from datetime import UTC, datetime

from sqlalchemy import DateTime, create_engine, event
from sqlalchemy.engine import Dialect, Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.types import TypeDecorator

from app.core.config import PROJECT_ROOT, normalize_database_url, settings


class UTCDateTime(TypeDecorator[datetime]):
    """Stores timezone-aware datetimes as UTC."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(
        self, value: datetime | None, dialect: Dialect
    ) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Datetime values must be timezone-aware")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(
        self, value: datetime | None, dialect: Dialect
    ) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC)


def create_sqlite_engine(url: str) -> Engine:
    """Create a SQLite engine with foreign keys and in-memory test support."""
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool if url == "sqlite://" else None,
        pool_pre_ping=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(
        dbapi_connection: sqlite3.Connection, _connection_record: object
    ) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def create_database_engine(url: str) -> Engine:
    """Create the configured database engine without forcing SQLite options."""
    normalized = normalize_database_url(url)
    if normalized.startswith("sqlite:"):
        return create_sqlite_engine(normalized)
    return create_engine(normalized, pool_pre_ping=True)


class Base(DeclarativeBase):
    pass


PROJECT_ROOT.joinpath("data").mkdir(exist_ok=True)

engine = create_database_engine(settings.database_url)
SessionFactory = sessionmaker(bind=engine, expire_on_commit=False)
