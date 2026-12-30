from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import settings
from app.security.principal import (
    PrincipalAuthenticationError,
    PrincipalAuthenticator,
    PrincipalType,
    SignedPrincipalCodec,
)
from app.security.rate_limit import InMemoryRateLimiter, RateLimitExceeded
from app.security.redaction import redact_mapping, redact_text


class MutableClock:
    def __init__(self) -> None:
        self.current = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self.current


def test_signed_principal_round_trip_and_tamper_rejection() -> None:
    now = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
    codec = SignedPrincipalCodec("signing-secret")
    token = codec.issue(
        subject_id="demo-user-a",
        principal_type=PrincipalType.USER,
        tenant_id="demo",
        roles={"customer"},
        ttl_seconds=300,
        now=now,
    )

    principal = codec.verify(
        token,
        expected_type=PrincipalType.USER,
        now=now + timedelta(seconds=30),
    )

    assert principal.subject_id == "demo-user-a"
    assert principal.tenant_id == "demo"
    assert principal.roles == frozenset({"customer"})
    with pytest.raises(PrincipalAuthenticationError):
        codec.verify(
            token + "tampered",
            expected_type=PrincipalType.USER,
            now=now,
        )
    with pytest.raises(PrincipalAuthenticationError):
        codec.verify(
            token,
            expected_type=PrincipalType.OPERATOR,
            now=now,
        )
    with pytest.raises(PrincipalAuthenticationError, match="expired"):
        codec.verify(
            token,
            expected_type=PrincipalType.USER,
            now=now + timedelta(seconds=301),
        )


def test_principal_authenticator_supports_development_headers() -> None:
    authenticator = PrincipalAuthenticator(
        mode="local",
        signing_secret="",
        local_tenant_id="demo",
    )

    principal = authenticator.authenticate(
        {"X-User-Id": "demo-user-a"},
        expected_type=PrincipalType.USER,
    )

    assert principal.subject_id == "demo-user-a"
    assert principal.tenant_id == "demo"


def test_local_authenticator_accepts_a_signed_bearer_token() -> None:
    codec = SignedPrincipalCodec("local-bearer-secret")
    authenticator = PrincipalAuthenticator(
        mode="local",
        signing_secret="local-bearer-secret",
        local_tenant_id="demo",
    )
    token = codec.issue(
        subject_id="demo-user-a",
        principal_type=PrincipalType.USER,
        tenant_id="demo",
    )

    principal = authenticator.authenticate(
        {"Authorization": f"Bearer {token}"},
        expected_type=PrincipalType.USER,
    )

    assert principal.subject_id == "demo-user-a"


def test_production_requires_signed_auth_secret_and_secure_cookie(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "auth_mode", "local")
    monkeypatch.setattr(settings, "principal_signing_secret", "")
    monkeypatch.setattr(settings, "refresh_cookie_secure", False)

    with pytest.raises(RuntimeError, match="AUTH_MODE=signed"):
        settings.validate_runtime_security()

    monkeypatch.setattr(settings, "auth_mode", "signed")
    with pytest.raises(RuntimeError, match="PRINCIPAL_SIGNING_SECRET"):
        settings.validate_runtime_security()

    monkeypatch.setattr(settings, "principal_signing_secret", "production-secret")
    with pytest.raises(RuntimeError, match="at least 32 characters"):
        settings.validate_runtime_security()

    monkeypatch.setattr(
        settings,
        "principal_signing_secret",
        "production-signing-secret-with-enough-random-length",
    )
    with pytest.raises(RuntimeError, match="REFRESH_COOKIE_SECURE"):
        settings.validate_runtime_security()

    monkeypatch.setattr(settings, "refresh_cookie_secure", True)
    settings.validate_runtime_security()


def test_rate_limiter_removes_old_requests_after_the_window() -> None:
    clock = MutableClock()
    limiter = InMemoryRateLimiter(clock)
    limiter.allow("user:demo:user-a", limit=2, window_seconds=60)
    limiter.allow("user:demo:user-a", limit=2, window_seconds=60)

    with pytest.raises(RateLimitExceeded) as error:
        limiter.allow("user:demo:user-a", limit=2, window_seconds=60)
    assert error.value.retry_after_seconds == 60

    clock.current += timedelta(seconds=61)
    limiter.allow("user:demo:user-a", limit=2, window_seconds=60)


def test_redaction_masks_contact_fields_and_embedded_values() -> None:
    payload = redact_mapping(
        {
            "phone": "13800138000",
            "note": "请联系 buyer@example.com 或 13900139000",
            "nested": {"token": "secret-value", "ticket": "R-1"},
        }
    )

    assert payload["phone"] == "[REDACTED]"
    assert payload["nested"]["token"] == "[REDACTED]"
    assert "buyer@example.com" not in payload["note"]
    assert "13900139000" not in payload["note"]
    assert redact_text("user@example.com") == "[REDACTED_EMAIL]"
