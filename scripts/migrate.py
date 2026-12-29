"""Upgrade the configured ShopCare Agent database without deleting data."""

from app.core.config import settings
from app.db_migrations import database_revision, upgrade_database


def main() -> int:
    upgrade_database(settings.database_url)
    print(f"Database upgraded successfully to {database_revision(settings.database_url)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
