import base64
import hashlib
import hmac
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum


class PrincipalType(StrEnum):
    USER = "USER"
    OPERATOR = "OPERATOR"


class PrincipalAuthenticationError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Principal:
    subject_id: str
    principal_type: PrincipalType
    tenant_id: str
    roles: frozenset[str]
    expires_at: datetime


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


class SignedPrincipalCodec:
    """Internal compact HMAC token; replaceable by an external JWT verifier."""

    def __init__(self, secret: str) -> None:
        if not secret:
            raise ValueError("A principal signing secret is required")
        self._secret = secret.encode("utf-8")

    def _sign(self, payload: bytes) -> bytes:
        return hmac.new(self._secret, payload, hashlib.sha256).digest()

    def issue(
        self,
        *,
        subject_id: str,
        principal_type: PrincipalType,
        tenant_id: str,
        roles: frozenset[str] | set[str] = frozenset(),
        ttl_seconds: int = 900,
        now: datetime | None = None,
    ) -> str:
        issued_at = now or datetime.now(UTC)
        expires_at = issued_at + timedelta(seconds=ttl_seconds)
        claims = {
            "sub": subject_id,
            "typ": principal_type.value,
            "tenant_id": tenant_id,
            "roles": sorted(roles),
            "iat": int(issued_at.timestamp()),
            "exp": int(expires_at.timestamp()),
        }
        payload = json.dumps(
            claims,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return f"{_b64encode(payload)}.{_b64encode(self._sign(payload))}"

    def verify(
        self,
        token: str,
        *,
        expected_type: PrincipalType,
        now: datetime | None = None,
    ) -> Principal:
        try:
            encoded_payload, encoded_signature = token.split(".", 1)
            payload = _b64decode(encoded_payload)
            signature = _b64decode(encoded_signature)
        except (ValueError, TypeError) as error:
            raise PrincipalAuthenticationError("Malformed bearer token") from error
        if not hmac.compare_digest(signature, self._sign(payload)):
            raise PrincipalAuthenticationError("Invalid bearer token signature")
        try:
            claims = json.loads(payload)
            principal_type = PrincipalType(claims["typ"])
            subject_id = str(claims["sub"])
            tenant_id = str(claims["tenant_id"])
            roles = frozenset(str(role) for role in claims.get("roles", []))
            expires_at = datetime.fromtimestamp(int(claims["exp"]), tz=UTC)
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
            raise PrincipalAuthenticationError("Malformed bearer claims") from error
        if principal_type is not expected_type:
            raise PrincipalAuthenticationError("Bearer token has the wrong principal type")
        if not subject_id or not tenant_id:
            raise PrincipalAuthenticationError("Principal identity is incomplete")
        if (now or datetime.now(UTC)) >= expires_at:
            raise PrincipalAuthenticationError("Bearer token has expired")
        return Principal(
            subject_id=subject_id,
            principal_type=principal_type,
            tenant_id=tenant_id,
            roles=roles,
            expires_at=expires_at,
        )


class PrincipalAuthenticator:
    """Use local demo headers or signed bearer tokens according to configuration."""

    def __init__(
        self,
        *,
        mode: str,
        signing_secret: str,
        local_tenant_id: str = "demo",
    ) -> None:
        if mode not in {"local", "signed"}:
            raise ValueError("auth mode must be 'local' or 'signed'")
        self._mode = mode
        self._local_tenant_id = local_tenant_id
        self._codec = (
            SignedPrincipalCodec(signing_secret)
            if signing_secret
            else None
        )

    def authenticate(
        self,
        headers: Mapping[str, str],
        *,
        expected_type: PrincipalType,
    ) -> Principal:
        normalized_headers = {key.lower(): value for key, value in headers.items()}
        authorization = normalized_headers.get("authorization", "")
        if self._mode == "signed":
            if not authorization.startswith("Bearer "):
                raise PrincipalAuthenticationError("Bearer token is required")
            assert self._codec is not None
            return self._codec.verify(
                authorization.removeprefix("Bearer ").strip(),
                expected_type=expected_type,
            )

        if authorization:
            if not authorization.startswith("Bearer ") or self._codec is None:
                raise PrincipalAuthenticationError("Invalid bearer token")
            return self._codec.verify(
                authorization.removeprefix("Bearer ").strip(),
                expected_type=expected_type,
            )

        header_name = (
            "x-user-id"
            if expected_type is PrincipalType.USER
            else "x-operator-id"
        )
        subject_id = normalized_headers.get(header_name, "").strip()
        if not subject_id or len(subject_id) > 64:
            raise PrincipalAuthenticationError("Principal header is required")
        if not subject_id.replace("-", "").replace("_", "").isalnum():
            raise PrincipalAuthenticationError("Invalid principal identity")
        return Principal(
            subject_id=subject_id,
            principal_type=expected_type,
            tenant_id=self._local_tenant_id,
            roles=frozenset(),
            expires_at=datetime.now(UTC) + timedelta(minutes=5),
        )
