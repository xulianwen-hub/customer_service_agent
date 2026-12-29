"""Registration, login and cookie-backed session renewal."""

from typing import Literal

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel, EmailStr, Field, field_validator

from app.api.dependencies import OperatorId, UserId
from app.core.config import settings
from app.security.principal import PrincipalType
from app.security.rate_limit import InMemoryRateLimiter
from app.services.auth import (
    AuthenticatedPrincipal,
    AuthResult,
    AuthService,
    SessionInvalidError,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

USER_REFRESH_COOKIE = "shopcare_user_refresh"
OPERATOR_REFRESH_COOKIE = "shopcare_operator_refresh"
REFRESH_COOKIE_PATH = "/api/auth"


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=100)

    @field_validator("display_name")
    @classmethod
    def display_name_must_not_be_blank(cls, value: str) -> str:
        display_name = value.strip()
        if not display_name:
            raise ValueError("display_name must not be blank")
        return display_name


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class PrincipalResponse(BaseModel):
    id: str
    type: Literal["USER", "OPERATOR"]
    display_name: str
    email: str | None
    roles: list[str]
    tenant_id: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    principal: PrincipalResponse


def get_auth_service(request: Request) -> AuthService:
    service = getattr(request.app.state, "auth_service", None)
    if service is None:
        raise RuntimeError("Authentication service is not configured")
    return service


def enforce_auth_rate_limit(request: Request, *, endpoint: str) -> None:
    limiter: InMemoryRateLimiter | None = getattr(
        request.app.state, "rate_limiter", None
    )
    if limiter is None:
        return
    client = request.client.host if request.client else "unknown"
    limiter.allow(
        f"auth:{endpoint}:{client}",
        limit=settings.auth_rate_limit,
        window_seconds=settings.rate_limit_window_seconds,
    )


def principal_response(principal: AuthenticatedPrincipal) -> PrincipalResponse:
    return PrincipalResponse(
        id=principal.subject_id,
        type=principal.principal_type.value,
        display_name=principal.display_name,
        email=principal.email,
        roles=list(principal.roles),
        tenant_id=principal.tenant_id,
    )


def auth_response(result: AuthResult) -> AuthResponse:
    return AuthResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
        principal=principal_response(result.principal),
    )


def set_refresh_cookie(
    response: Response,
    refresh_token: str,
    *,
    cookie_name: str,
) -> None:
    response.set_cookie(
        key=cookie_name,
        value=refresh_token,
        max_age=settings.refresh_token_ttl_seconds,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite="lax",
        path=REFRESH_COOKIE_PATH,
    )


def clear_refresh_cookie(response: Response, *, cookie_name: str) -> None:
    response.delete_cookie(
        key=cookie_name,
        path=REFRESH_COOKIE_PATH,
        secure=settings.refresh_cookie_secure,
        httponly=True,
        samesite="lax",
    )


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
) -> AuthResponse:
    enforce_auth_rate_limit(request, endpoint="register")
    result = get_auth_service(request).register_customer(
        email=body.email,
        password=body.password,
        display_name=body.display_name,
    )
    set_refresh_cookie(response, result.refresh_token, cookie_name=USER_REFRESH_COOKIE)
    response.headers["Cache-Control"] = "no-store"
    return auth_response(result)


@router.post("/login", response_model=AuthResponse)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
) -> AuthResponse:
    enforce_auth_rate_limit(request, endpoint="login")
    result = get_auth_service(request).login_customer(
        email=body.email,
        password=body.password,
    )
    set_refresh_cookie(response, result.refresh_token, cookie_name=USER_REFRESH_COOKIE)
    response.headers["Cache-Control"] = "no-store"
    return auth_response(result)


@router.post("/operator/login", response_model=AuthResponse)
def operator_login(
    body: LoginRequest,
    request: Request,
    response: Response,
) -> AuthResponse:
    enforce_auth_rate_limit(request, endpoint="operator-login")
    result = get_auth_service(request).login_operator(
        email=body.email,
        password=body.password,
    )
    set_refresh_cookie(
        response,
        result.refresh_token,
        cookie_name=OPERATOR_REFRESH_COOKIE,
    )
    response.headers["Cache-Control"] = "no-store"
    return auth_response(result)


@router.post("/refresh", response_model=AuthResponse)
def refresh(
    request: Request,
    response: Response,
) -> AuthResponse:
    refresh_token = request.cookies.get(USER_REFRESH_COOKIE)
    if not refresh_token:
        raise SessionInvalidError()
    result = get_auth_service(request).refresh(
        refresh_token,
        expected_type=PrincipalType.USER,
    )
    set_refresh_cookie(response, result.refresh_token, cookie_name=USER_REFRESH_COOKIE)
    response.headers["Cache-Control"] = "no-store"
    return auth_response(result)


@router.post("/operator/refresh", response_model=AuthResponse)
def operator_refresh(
    request: Request,
    response: Response,
) -> AuthResponse:
    refresh_token = request.cookies.get(OPERATOR_REFRESH_COOKIE)
    if not refresh_token:
        raise SessionInvalidError()
    result = get_auth_service(request).refresh(
        refresh_token,
        expected_type=PrincipalType.OPERATOR,
    )
    set_refresh_cookie(
        response,
        result.refresh_token,
        cookie_name=OPERATOR_REFRESH_COOKIE,
    )
    response.headers["Cache-Control"] = "no-store"
    return auth_response(result)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response) -> None:
    get_auth_service(request).logout(request.cookies.get(USER_REFRESH_COOKIE))
    clear_refresh_cookie(response, cookie_name=USER_REFRESH_COOKIE)


@router.post("/operator/logout", status_code=status.HTTP_204_NO_CONTENT)
def operator_logout(request: Request, response: Response) -> None:
    get_auth_service(request).logout(request.cookies.get(OPERATOR_REFRESH_COOKIE))
    clear_refresh_cookie(response, cookie_name=OPERATOR_REFRESH_COOKIE)


@router.get("/me", response_model=PrincipalResponse)
def me(
    request: Request,
    user_id: UserId,
) -> PrincipalResponse:
    principal = getattr(request.state, "principal", None)
    if principal is None:
        raise SessionInvalidError()
    return principal_response(
        get_auth_service(request).user_profile(
            user_id=user_id,
            tenant_id=principal.tenant_id,
        )
    )


@router.get("/operator/me", response_model=PrincipalResponse)
def operator_me(
    request: Request,
    operator_id: OperatorId,
) -> PrincipalResponse:
    principal = getattr(request.state, "principal", None)
    if principal is None:
        raise SessionInvalidError()
    return principal_response(
        get_auth_service(request).operator_profile(
            operator_id=operator_id,
            tenant_id=principal.tenant_id,
        )
    )
