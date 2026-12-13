"""Rebuild the demo database."""

from app.db import Base, SessionFactory, engine
from app.demo_data import seed_demo_data


def seed() -> None:
    """Rebuild the demo database, discarding any existing demo data."""
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    seed_demo_data(SessionFactory)
    print("Demo data seeded successfully.")


if __name__ == "__main__":
    seed()
