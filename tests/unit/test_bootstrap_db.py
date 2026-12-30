from pathlib import Path

from app.db_migrations import database_revision
from scripts.bootstrap_db import bootstrap_database


def sqlite_url(path: Path) -> str:
    return f"sqlite:///{path.as_posix()}"


def test_bootstrap_applies_migrations_without_seeding_when_disabled(
    tmp_path: Path,
) -> None:
    url = sqlite_url(tmp_path / "empty.db")

    summary = bootstrap_database(url, seed_demo=False)

    assert summary.revision == "0007_authentication"
    assert summary.seeded_demo_data is False
    assert summary.users == 0
    assert summary.operators == 0
    assert summary.orders == 0
    assert database_revision(url) == "0007_authentication"


def test_demo_seed_is_applied_once_and_is_idempotent_on_restart(
    tmp_path: Path,
) -> None:
    url = sqlite_url(tmp_path / "demo.db")

    first = bootstrap_database(url, seed_demo=True)
    second = bootstrap_database(url, seed_demo=True)

    assert first.seeded_demo_data is True
    assert first.users == 2
    assert first.operators == 2
    assert first.orders == 10
    assert second.seeded_demo_data is False
    assert second.users == first.users
    assert second.operators == first.operators
    assert second.orders == first.orders
