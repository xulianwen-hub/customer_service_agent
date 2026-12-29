import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock
from app.domain.reliability import CallbackProcessingStatus
from app.integrations.contracts import ExternalRefundStatus, RefundReceipt
from app.models import (
    AfterSalesTicket,
    OperatorCommandRecord,
    ProviderCallbackEvent,
    RefundAttempt,
    RefundRecord,
)
from app.services.refund_results import apply_refund_receipt


class CallbackAuthenticationError(Exception):
    pass


class CallbackPayloadError(ValueError):
    pass


class CallbackNotConfiguredError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class CallbackResult:
    accepted: bool
    duplicate: bool
    processing_status: str


@dataclass(frozen=True, slots=True)
class ParsedPaymentCallback:
    external_event_id: str
    event_type: str
    status: ExternalRefundStatus
    idempotency_key: str | None
    provider_refund_id: str | None
    failure_code: str | None
    failure_message: str | None
    raw: dict[str, Any]


class PaymentCallbackService:
    provider = "sandbox-payment"

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        clock: Clock,
        secret: str,
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock
        self._secret = secret

    def signature_for(self, raw_body: bytes) -> str:
        if not self._secret:
            raise CallbackNotConfiguredError("Payment callback secret is not configured")
        digest = hmac.new(
            self._secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()
        return f"sha256={digest}"

    def verify_signature(self, raw_body: bytes, signature: str) -> None:
        expected = self.signature_for(raw_body)
        supplied = signature.strip()
        if not supplied.startswith("sha256="):
            supplied = f"sha256={supplied}"
        if not hmac.compare_digest(expected, supplied):
            raise CallbackAuthenticationError("Invalid callback signature")

    @staticmethod
    def parse(raw_body: bytes) -> ParsedPaymentCallback:
        try:
            payload = json.loads(raw_body)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise CallbackPayloadError("Callback body is not valid JSON") from error
        if not isinstance(payload, dict):
            raise CallbackPayloadError("Callback body must be a JSON object")

        external_event_id = str(payload.get("event_id", "")).strip()
        event_type = str(payload.get("event_type", "")).strip()
        status_value = str(payload.get("status", "")).strip().upper()
        idempotency_key = str(payload.get("idempotency_key", "")).strip() or None
        provider_refund_id = (
            str(payload.get("provider_refund_id", "")).strip() or None
        )
        if not external_event_id or len(external_event_id) > 128:
            raise CallbackPayloadError("event_id is required")
        if not event_type or len(event_type) > 64:
            raise CallbackPayloadError("event_type is required")
        if not idempotency_key and not provider_refund_id:
            raise CallbackPayloadError(
                "idempotency_key or provider_refund_id is required"
            )
        try:
            status = ExternalRefundStatus(status_value)
        except ValueError as error:
            raise CallbackPayloadError("Unsupported refund status") from error
        failure_code = str(payload.get("failure_code", "")).strip() or None
        failure_message = str(payload.get("failure_message", "")).strip() or None
        return ParsedPaymentCallback(
            external_event_id=external_event_id,
            event_type=event_type,
            status=status,
            idempotency_key=idempotency_key,
            provider_refund_id=provider_refund_id,
            failure_code=failure_code,
            failure_message=failure_message,
            raw=payload,
        )

    def _existing_result(self, parsed: ParsedPaymentCallback) -> CallbackResult | None:
        with self._session_factory() as session:
            existing = session.scalar(
                select(ProviderCallbackEvent).where(
                    ProviderCallbackEvent.provider == self.provider,
                    ProviderCallbackEvent.external_event_id
                    == parsed.external_event_id,
                )
            )
            if existing is None:
                return None
            return CallbackResult(
                accepted=True,
                duplicate=True,
                processing_status=existing.processing_status,
            )

    def process(self, raw_body: bytes, signature: str) -> CallbackResult:
        self.verify_signature(raw_body, signature)
        parsed = self.parse(raw_body)
        existing = self._existing_result(parsed)
        if existing is not None:
            return existing

        try:
            with self._session_factory() as session:
                with session.begin():
                    attempt = None
                    if parsed.idempotency_key is not None:
                        attempt = session.scalar(
                            select(RefundAttempt).where(
                                RefundAttempt.idempotency_key
                                == parsed.idempotency_key
                            )
                        )
                    if attempt is None and parsed.provider_refund_id is not None:
                        attempt = session.scalar(
                            select(RefundAttempt).where(
                                RefundAttempt.provider_refund_id
                                == parsed.provider_refund_id
                            )
                        )

                    now = self._clock.now()
                    if attempt is None:
                        callback = ProviderCallbackEvent(
                            callback_id=str(uuid4()),
                            provider=self.provider,
                            external_event_id=parsed.external_event_id,
                            event_type=parsed.event_type,
                            idempotency_key=parsed.idempotency_key,
                            provider_refund_id=parsed.provider_refund_id,
                            payload=parsed.raw,
                            processing_status=CallbackProcessingStatus.IGNORED.value,
                            processing_error="Refund attempt was not found",
                            received_at=now,
                            processed_at=now,
                        )
                        session.add(callback)
                        return CallbackResult(
                            accepted=True,
                            duplicate=False,
                            processing_status=callback.processing_status,
                        )

                    if (
                        attempt.provider_refund_id is not None
                        and parsed.provider_refund_id is not None
                        and attempt.provider_refund_id != parsed.provider_refund_id
                    ):
                        raise CallbackPayloadError(
                            "provider_refund_id does not match the local attempt"
                        )
                    refund = session.get(RefundRecord, attempt.refund_id)
                    ticket = (
                        session.get(AfterSalesTicket, refund.ticket_id)
                        if refund is not None
                        else None
                    )
                    command = (
                        session.get(OperatorCommandRecord, attempt.command_id)
                        if attempt.command_id is not None
                        else None
                    )
                    if refund is None or ticket is None or command is None:
                        raise RuntimeError("Refund callback references incomplete state")

                    apply_refund_receipt(
                        session,
                        attempt=attempt,
                        refund=refund,
                        ticket=ticket,
                        command=command,
                        receipt=RefundReceipt(
                            provider_refund_id=(
                                parsed.provider_refund_id
                                or attempt.provider_refund_id
                            ),
                            status=parsed.status,
                            failure_code=parsed.failure_code,
                            failure_message=parsed.failure_message,
                        ),
                        occurred_at=now,
                    )
                    callback = ProviderCallbackEvent(
                        callback_id=str(uuid4()),
                        provider=self.provider,
                        external_event_id=parsed.external_event_id,
                        event_type=parsed.event_type,
                        idempotency_key=parsed.idempotency_key,
                        provider_refund_id=parsed.provider_refund_id,
                        payload=parsed.raw,
                        processing_status=CallbackProcessingStatus.PROCESSED.value,
                        received_at=now,
                        processed_at=now,
                    )
                    session.add(callback)
                    return CallbackResult(
                        accepted=True,
                        duplicate=False,
                        processing_status=callback.processing_status,
                    )
        except IntegrityError:
            existing = self._existing_result(parsed)
            if existing is not None:
                return existing
            raise
