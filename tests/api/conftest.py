"""Test-only defaults for legacy API tests that predate the login endpoints.

Production defaults to signed bearer tokens. The older API tests still exercise
business endpoints with development identity headers, so they opt into the local
authenticator. Authentication tests explicitly use signed tokens.
"""

import pytest

from app.core.config import settings


@pytest.fixture(autouse=True)
def use_local_auth_for_legacy_api_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_mode", "local")
