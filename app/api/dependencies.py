from typing import Annotated

from fastapi import Depends, Request

from app.core.config import settings
from app.models import Operator, Tenant, User
from app.security.principal import (
    Principal,
    PrincipalAuthenticationError,
    PrincipalType,
)
from app.security.rate_limit import InMemoryRateLimiter


def _authenticate(
    request: Request,
    *,
    expected_type: PrincipalType,
) -> Principal:
    authenticator = getattr(request.app.state, "principal_authenticator", None)
    if authenticator is None:
        raise PrincipalAuthenticationError("Authentication service is not configured")
    principal = authenticator.authenticate(
        request.headers,
        expected_type=expected_type,
    )

    rate_limiter: InMemoryRateLimiter | None = getattr(
        request.app.state, "rate_limiter", None
    )
    if rate_limiter is not None:
        limit = (
            settings.user_rate_limit
            if expected_type is PrincipalType.USER
            else settings.operator_rate_limit
        )
        rate_limiter.allow(
            f"{expected_type.value}:{principal.tenant_id}:{principal.subject_id}",
            limit=limit,
            window_seconds=settings.rate_limit_window_seconds,
        )

    commerce = getattr(request.app.state, "commerce_service", None)
    session_factory = getattr(commerce, "_session_factory", None)
    if session_factory is not None:
        with session_factory() as session:
            tenant = session.get(Tenant, principal.tenant_id)
            actor = (
                session.get(User, principal.subject_id)
                if expected_type is PrincipalType.USER
                else session.get(Operator, principal.subject_id)
            )
            if (
                tenant is None
                or not tenant.is_active
                or actor is None
                or actor.tenant_id != principal.tenant_id
            ):
                raise PrincipalAuthenticationError(
                    "Principal does not belong to an active tenant"
                )
    request.state.principal = principal
    return principal


def resolve_user_id(request: Request) -> str:
    return _authenticate(
        request,
        expected_type=PrincipalType.USER,
    ).subject_id


def resolve_operator_id(request: Request) -> str:
    return _authenticate(
        request,
        expected_type=PrincipalType.OPERATOR,
    ).subject_id


UserId = Annotated[str, Depends(resolve_user_id)]
OperatorId = Annotated[str, Depends(resolve_operator_id)]
