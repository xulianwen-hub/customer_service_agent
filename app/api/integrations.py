from typing import Annotated

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from app.services.payment_callbacks import (
    CallbackAuthenticationError,
    CallbackNotConfiguredError,
    CallbackPayloadError,
    PaymentCallbackService,
)

router = APIRouter(prefix="/api/integrations", tags=["integrations"])


def get_callback_service(request: Request) -> PaymentCallbackService:
    service = getattr(request.app.state, "payment_callback_service", None)
    if service is None:
        raise CallbackNotConfiguredError("Payment callback service is not configured")
    return service


@router.post("/payments/callback", response_model=None)
async def payment_callback(
    request: Request,
    signature: Annotated[str | None, Header(alias="X-Payment-Signature")] = None,
) -> dict | JSONResponse:
    """Verify and idempotently consume a signed payment provider callback."""
    raw_body = await request.body()
    try:
        service = get_callback_service(request)
        if signature is None:
            raise CallbackAuthenticationError("Missing callback signature")
        result = service.process(raw_body, signature)
    except CallbackAuthenticationError as error:
        return JSONResponse(
            status_code=401,
            content={
                "error": {
                    "code": "invalid_callback_signature",
                    "message": str(error),
                }
            },
        )
    except CallbackPayloadError as error:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "invalid_callback_payload",
                    "message": str(error),
                }
            },
        )
    except CallbackNotConfiguredError as error:
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "code": "callback_not_configured",
                    "message": str(error),
                }
            },
        )
    return {
        "status": "accepted",
        "duplicate": result.duplicate,
        "processing_status": result.processing_status,
    }
