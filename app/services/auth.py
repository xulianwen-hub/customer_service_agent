"""Account registration, password login and revocable refresh sessions."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock
from app.models import AuthSession, Operator, Tenant, User
from app.security.passwords import hash_password, verify_dummy_password, verify_password
from app.security.principal import PrincipalType, SignedPrincipalCodec


class AuthError(Exception):
    """An authentication failure with a stable HTTP-facing shape."""

    def __init__(self, code: str, message: str, status_code: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class InvalidCredentialsError(AuthError):
    def __init__(self) -> None:
        super().__init__(
            "invalid_credentials",
            "邮箱或密码不正确。",
            401,
        )


class EmailAlreadyRegisteredError(AuthError):
    def __init__(self) -> None:
        super().__init__(
            "email_already_registered",
            "该邮箱已经注册，请直接登录。",
            409,
        )


class SessionInvalidError(AuthError):
    def __init__(self) -> None:
        super().__init__(
            "session_expired",
            "登录状态已失效，请重新登录。",
            401,
        )


class AuthServiceUnavailableError(AuthError):
    def __init__(self) -> None:
        super().__init__(
            "auth_service_unavailable",
            "认证服务暂时不可用，请稍后重试。",
            503,
        )


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    subject_id: str
    principal_type: PrincipalType
    tenant_id: str
    roles: tuple[str, ...]
    display_name: str
    email: str | None


@dataclass(frozen=True, slots=True)
class AuthResult:
    access_token: str
    expires_in: int
    refresh_token: str
    principal: AuthenticatedPrincipal


class AuthService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        clock: Clock,
        token_codec: SignedPrincipalCodec,
        *,
        access_token_ttl_seconds: int,
        refresh_token_ttl_days: int,
        tenant_id: str = "demo",
    ) -> None:
        if access_token_ttl_seconds <= 0:
            raise ValueError("Access token lifetime must be positive")
        if refresh_token_ttl_days <= 0:
            raise ValueError("Refresh token lifetime must be positive")
        self._session_factory = session_factory
        self._clock = clock
        self._token_codec = token_codec
        self._access_token_ttl_seconds = access_token_ttl_seconds
        self._refresh_token_ttl = timedelta(days=refresh_token_ttl_days)
        self._tenant_id = tenant_id

    def register_customer(
        self,
        *,
        email: str,
        password: str,
        display_name: str,
    ) -> AuthResult:
        normalized_email = self._normalize_email(email)
        normalized_name = display_name.strip()
        if not normalized_name:
            raise ValueError("Display name must not be blank")
        now = self._clock.now()
        user_id = f"user-{uuid4().hex}"

        with self._session_factory() as session:
            tenant = session.get(Tenant, self._tenant_id)
            if tenant is None or not tenant.is_active:
                raise AuthServiceUnavailableError()
            if session.scalar(select(User).where(User.email == normalized_email)):
                raise EmailAlreadyRegisteredError()

            user = User(
                user_id=user_id,
                tenant_id=self._tenant_id,
                display_name=normalized_name,
                email=normalized_email,
                password_hash=hash_password(password),
                created_at=now,
            )
            session.add(user)
            session_row, refresh_token = self._new_session(
                principal_type=PrincipalType.USER,
                subject_id=user_id,
                tenant_id=self._tenant_id,
                now=now,
            )
            session.add(session_row)
            try:
                session.commit()
            except IntegrityError as error:
                session.rollback()
                raise EmailAlreadyRegisteredError() from error

        principal = AuthenticatedPrincipal(
            subject_id=user_id,
            principal_type=PrincipalType.USER,
            tenant_id=self._tenant_id,
            roles=(),
            display_name=normalized_name,
            email=normalized_email,
        )
        return self._result(principal, refresh_token, now)

    def login_customer(self, *, email: str, password: str) -> AuthResult:
        normalized_email = self._normalize_email(email)
        now = self._clock.now()
        with self._session_factory() as session:
            user = session.scalar(select(User).where(User.email == normalized_email))
            if user is None or not user.password_hash:
                verify_dummy_password(password)
                raise InvalidCredentialsError()
            if not verify_password(password, user.password_hash):
                raise InvalidCredentialsError()
            if not self._active_tenant(session, user.tenant_id):
                verify_dummy_password(password)
                raise InvalidCredentialsError()
            session_row, refresh_token = self._new_session(
                principal_type=PrincipalType.USER,
                subject_id=user.user_id,
                tenant_id=user.tenant_id,
                now=now,
            )
            session.add(session_row)
            session.commit()
            principal = self._user_principal(user)

        return self._result(principal, refresh_token, now)

    def login_operator(self, *, email: str, password: str) -> AuthResult:
        normalized_email = self._normalize_email(email)
        now = self._clock.now()
        with self._session_factory() as session:
            operator = session.scalar(
                select(Operator).where(Operator.email == normalized_email)
            )
            if operator is None or not operator.password_hash:
                verify_dummy_password(password)
                raise InvalidCredentialsError()
            if not verify_password(password, operator.password_hash):
                raise InvalidCredentialsError()
            if not operator.is_active or not self._active_tenant(
                session, operator.tenant_id
            ):
                verify_dummy_password(password)
                raise InvalidCredentialsError()
            session_row, refresh_token = self._new_session(
                principal_type=PrincipalType.OPERATOR,
                subject_id=operator.operator_id,
                tenant_id=operator.tenant_id,
                now=now,
            )
            session.add(session_row)
            session.commit()
            principal = self._operator_principal(operator)

        return self._result(principal, refresh_token, now)

    def refresh(self, refresh_token: str, *, expected_type: PrincipalType) -> AuthResult:
        now = self._clock.now()
        token_hash = self._hash_refresh_token(refresh_token)
        with self._session_factory() as session:
            auth_session = session.scalar(
                select(AuthSession).where(AuthSession.token_hash == token_hash)
            )
            if (
                auth_session is None
                or auth_session.principal_type != expected_type.value
                or auth_session.revoked_at is not None
                or auth_session.expires_at <= now
            ):
                raise SessionInvalidError()

            if expected_type is PrincipalType.USER:
                actor = session.get(User, auth_session.subject_id)
                principal = (
                    self._user_principal(actor)
                    if actor is not None
                    else None
                )
            else:
                actor = session.get(Operator, auth_session.subject_id)
                principal = (
                    self._operator_principal(actor)
                    if actor is not None and actor.is_active
                    else None
                )

            if (
                principal is None
                or principal.tenant_id != auth_session.tenant_id
                or not self._active_tenant(session, principal.tenant_id)
            ):
                auth_session.revoked_at = now
                session.commit()
                raise SessionInvalidError()

            revocation = session.execute(
                update(AuthSession)
                .where(
                    AuthSession.session_id == auth_session.session_id,
                    AuthSession.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )
            if revocation.rowcount != 1:
                session.rollback()
                raise SessionInvalidError()

            session_row, new_refresh_token = self._new_session(
                principal_type=expected_type,
                subject_id=principal.subject_id,
                tenant_id=principal.tenant_id,
                now=now,
            )
            session.add(session_row)
            session.commit()

        return self._result(principal, new_refresh_token, now)

    def logout(self, refresh_token: str | None) -> None:
        if not refresh_token:
            return
        now = self._clock.now()
        with self._session_factory() as session:
            session.execute(
                update(AuthSession)
                .where(
                    AuthSession.token_hash == self._hash_refresh_token(refresh_token),
                    AuthSession.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )
            session.commit()

    def user_profile(self, *, user_id: str, tenant_id: str) -> AuthenticatedPrincipal:
        with self._session_factory() as session:
            user = session.get(User, user_id)
            if (
                user is None
                or user.tenant_id != tenant_id
                or not self._active_tenant(session, tenant_id)
            ):
                raise SessionInvalidError()
            return self._user_principal(user)

    def operator_profile(
        self, *, operator_id: str, tenant_id: str
    ) -> AuthenticatedPrincipal:
        with self._session_factory() as session:
            operator = session.get(Operator, operator_id)
            if (
                operator is None
                or operator.tenant_id != tenant_id
                or not operator.is_active
                or not self._active_tenant(session, tenant_id)
            ):
                raise SessionInvalidError()
            return self._operator_principal(operator)

    def _result(
        self,
        principal: AuthenticatedPrincipal,
        refresh_token: str,
        now: datetime,
    ) -> AuthResult:
        access_token = self._token_codec.issue(
            subject_id=principal.subject_id,
            principal_type=principal.principal_type,
            tenant_id=principal.tenant_id,
            roles=frozenset(principal.roles),
            ttl_seconds=self._access_token_ttl_seconds,
            now=now,
        )
        return AuthResult(
            access_token=access_token,
            expires_in=self._access_token_ttl_seconds,
            refresh_token=refresh_token,
            principal=principal,
        )

    def _new_session(
        self,
        *,
        principal_type: PrincipalType,
        subject_id: str,
        tenant_id: str,
        now: datetime,
    ) -> tuple[AuthSession, str]:
        refresh_token = secrets.token_urlsafe(48)
        row = AuthSession(
            session_id=str(uuid4()),
            principal_type=principal_type.value,
            subject_id=subject_id,
            tenant_id=tenant_id,
            token_hash=self._hash_refresh_token(refresh_token),
            expires_at=now + self._refresh_token_ttl,
            created_at=now,
        )
        return row, refresh_token

    def _active_tenant(self, session: Session, tenant_id: str) -> bool:
        tenant = session.get(Tenant, tenant_id)
        return tenant is not None and tenant.is_active

    @staticmethod
    def _normalize_email(email: str) -> str:
        return email.strip().lower()

    @staticmethod
    def _hash_refresh_token(refresh_token: str) -> str:
        return hashlib.sha256(refresh_token.encode("utf-8")).hexdigest()

    @staticmethod
    def _user_principal(user: User) -> AuthenticatedPrincipal:
        return AuthenticatedPrincipal(
            subject_id=user.user_id,
            principal_type=PrincipalType.USER,
            tenant_id=user.tenant_id,
            roles=(),
            display_name=user.display_name,
            email=user.email,
        )

    @staticmethod
    def _operator_principal(operator: Operator) -> AuthenticatedPrincipal:
        return AuthenticatedPrincipal(
            subject_id=operator.operator_id,
            principal_type=PrincipalType.OPERATOR,
            tenant_id=operator.tenant_id,
            roles=(operator.role,),
            display_name=operator.display_name,
            email=operator.email,
        )
