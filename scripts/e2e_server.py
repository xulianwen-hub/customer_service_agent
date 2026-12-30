"""Start an isolated, seeded server for browser E2E tests."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

E2E_DIR = Path(tempfile.mkdtemp(prefix="shopcare-e2e-"))
DATABASE_FILE = E2E_DIR / "shopcare-e2e.db"
CHECKPOINT_FILE = E2E_DIR / "checkpoints-e2e.db"

os.environ["DATABASE_URL"] = f"sqlite:///{DATABASE_FILE.as_posix()}"
os.environ["CHECKPOINT_DATABASE_PATH"] = str(CHECKPOINT_FILE)
os.environ["APP_ENV"] = "development"
os.environ["AUTH_MODE"] = "signed"
os.environ["PRINCIPAL_SIGNING_SECRET"] = "shopcare-e2e-signing-secret"
os.environ["REFRESH_COOKIE_SECURE"] = "false"
os.environ["DEMO_MODE"] = "false"
os.environ["OUTBOX_POLL_INTERVAL_SECONDS"] = "0.2"
# The E2E flow does not call the model. Keep the key empty so startup also
# exercises the graceful model-unavailable fallback used by manual demos.
os.environ["DEEPSEEK_API_KEY"] = ""

from uvicorn import run  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.db import SessionFactory, engine  # noqa: E402
from app.db_migrations import upgrade_database  # noqa: E402
from app.showcase_data import seed_showcase_data  # noqa: E402


def main() -> None:
    upgrade_database(settings.database_url)
    seed_showcase_data(SessionFactory)
    try:
        run(
            "app.main:app",
            host="127.0.0.1",
            port=int(os.environ.get("E2E_PORT", "8011")),
            log_level="warning",
            access_log=False,
        )
    finally:
        engine.dispose()
        shutil.rmtree(E2E_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
