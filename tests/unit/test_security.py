from datetime import UTC, datetime, timedelta

import pytest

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
