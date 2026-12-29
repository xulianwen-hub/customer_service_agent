from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import AuthSession, Operator, User
from app.security.passwords import hash_password, verify_password
from app.security.principal import PrincipalType, SignedPrincipalCodec
from app.services.auth import (
    AuthService,
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    SessionInvalidError,
)

pytestmark = pytest.mark.usefixtures("seed_base")


class MutableClock:
    def __init__(self) -> None:
        self.current = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self.current


def make_auth_service(
    session_factory,
    clock=None,
    *,
    access_token_ttl_seconds: int = 900,
    refresh_token_ttl_days: int = 7,
) -> AuthService:
    return AuthService(
        session_factory,
        clock or MutableClock(),
        SignedPrincipalCodec("auth-service-test-secret"),
        access_token_ttl_seconds=access_token_ttl_seconds,
        refresh_token_ttl_days=refresh_token_ttl_days,
        tenant_id="demo",
    )


def configure_operator(
    session_factory,
    *,
    operator_id: str = "operator-1",
    email: str = "agent@example.com",
    password: str = "ShopCareAgent123!",
) -> None:
    with session_factory() as session:
        operator = session.get(Operator, operator_id)
        assert operator is not None
        operator.email = email
        operator.password_hash = hash_password(password)
        session.commit()


def test_registration_stores_a_password_hash_and_normalizes_email(session_factory) -> None:
    auth = make_auth_service(session_factory)

    result = auth.register_customer(
        email="New.User@Example.COM",
        password="ShopCareDemo123!",
        display_name="  New User  ",
    )

    assert result.principal.email == "new.user@example.com"
    assert result.principal.display_name == "New User"
    assert result.access_token
    assert result.refresh_token
    with session_factory() as session:
        user = session.scalar(select(User).where(User.email == "new.user@example.com"))
        assert user is not None
        assert user.display_name == "New User"
        assert user.password_hash is not None
        assert user.password_hash != "ShopCareDemo123!"
        assert verify_password("ShopCareDemo123!", user.password_hash)

    with pytest.raises(EmailAlreadyRegisteredError):
        auth.register_customer(
            email="new.user@example.com",
            password="AnotherPassword123!",
            display_name="Duplicate",
        )


def test_login_refresh_rotation_and_logout(session_factory) -> None:
    auth = make_auth_service(session_factory)
    registered = auth.register_customer(
        email="customer@example.com",
        password="ShopCareDemo123!",
        display_name="Customer",
    )

    login = auth.login_customer(
        email="CUSTOMER@example.com",
        password="ShopCareDemo123!",
    )
    assert login.access_token
    assert login.refresh_token != registered.refresh_token

    rotated = auth.refresh(login.refresh_token, expected_type=PrincipalType.USER)
    assert rotated.refresh_token != login.refresh_token

    with pytest.raises(SessionInvalidError):
        auth.refresh(login.refresh_token, expected_type=PrincipalType.USER)

    auth.logout(rotated.refresh_token)

    with pytest.raises(SessionInvalidError):
        auth.refresh(rotated.refresh_token, expected_type=PrincipalType.USER)


def test_wrong_password_and_unknown_email_share_the_same_failure(session_factory) -> None:
    auth = make_auth_service(session_factory)
    auth.register_customer(
        email="customer@example.com",
        password="ShopCareDemo123!",
        display_name="Customer",
    )

    with pytest.raises(InvalidCredentialsError):
        auth.login_customer(
            email="customer@example.com",
            password="WrongPassword123!",
        )
    with pytest.raises(InvalidCredentialsError):
        auth.login_customer(
            email="missing@example.com",
            password="ShopCareDemo123!",
        )


def test_refresh_tokens_expire_and_are_bound_to_a_principal_type(session_factory) -> None:
    clock = MutableClock()
    auth = make_auth_service(session_factory, clock)
    registered = auth.register_customer(
        email="customer@example.com",
        password="ShopCareDemo123!",
        display_name="Customer",
    )

    with pytest.raises(SessionInvalidError):
        auth.refresh(registered.refresh_token, expected_type=PrincipalType.OPERATOR)

    clock.current += timedelta(days=8)

    with pytest.raises(SessionInvalidError):
        auth.refresh(registered.refresh_token, expected_type=PrincipalType.USER)

    with session_factory() as session:
        stored = session.scalar(select(AuthSession).limit(1))
        assert stored is not None
        assert stored.token_hash != registered.refresh_token
        assert len(stored.token_hash) == 64


def test_operator_login_respects_the_active_flag_and_roles(session_factory) -> None:
    configure_operator(session_factory)
    auth = make_auth_service(session_factory)

    login = auth.login_operator(
        email="agent@example.com",
        password="ShopCareAgent123!",
    )
    assert login.principal.principal_type is PrincipalType.OPERATOR
    assert login.principal.roles == ("AFTER_SALES_AGENT",)

    with session_factory() as session:
        operator = session.get(Operator, "operator-1")
        assert operator is not None
        operator.is_active = False
        session.commit()

    with pytest.raises(InvalidCredentialsError):
        auth.login_operator(
            email="agent@example.com",
            password="ShopCareAgent123!",
        )
    with pytest.raises(SessionInvalidError):
        auth.operator_profile(operator_id="operator-1", tenant_id="demo")
