"""Rebuild the demo database."""

from sqlalchemy import text

from app.core.config import settings
from app.db import Base, SessionFactory, engine
from app.db_migrations import upgrade_database
from app.showcase_data import seed_showcase_data


def seed() -> None:
    """Rebuild the demo database, discarding any existing demo data."""
    Base.metadata.drop_all(engine)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
    engine.dispose()
    upgrade_database(settings.database_url)
    seed_showcase_data(SessionFactory)
    print("Demo data seeded successfully.")


if __name__ == "__main__":
    seed()
