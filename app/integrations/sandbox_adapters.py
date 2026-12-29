from collections.abc import Sequence
from hashlib import sha256
from threading import Lock

from app.integrations.contracts import (
    ExternalRefundStatus,
    IntegrationIdempotencyConflictError,
    IntegrationRecordNotFoundError,
    RefundCommand,
    RefundReceipt,
)


class SandboxPaymentAdapter:
    """A programmable payment sandbox for retry, failure and callback tests."""

    def __init__(
        self,
        outcomes: Sequence[ExternalRefundStatus | Exception] | None = None,
    ) -> None:
        self._outcomes = list(outcomes or [])
        self._lock = Lock()
        self._by_key: dict[str, tuple[RefundCommand, RefundReceipt]] = {}
        self._by_provider_id: dict[str, RefundReceipt] = {}
        self._commands: list[RefundCommand] = []

    @property
    def commands(self) -> tuple[RefundCommand, ...]:
        with self._lock:
            return tuple(self._commands)

    @staticmethod
    def _provider_id(idempotency_key: str) -> str:
        digest = sha256(idempotency_key.encode("utf-8")).hexdigest()[:24].upper()
        return f"SANDBOX-REFUND-{digest}"

    def create_refund(self, command: RefundCommand) -> RefundReceipt:
        with self._lock:
            existing = self._by_key.get(command.idempotency_key)
            if existing is not None:
                original, receipt = existing
                if original != command:
                    raise IntegrationIdempotencyConflictError(command.idempotency_key)
                return receipt

            outcome = (
                self._outcomes.pop(0)
                if self._outcomes
                else ExternalRefundStatus.SUCCEEDED
            )
            if isinstance(outcome, Exception):
                raise outcome
            receipt = RefundReceipt(
                provider_refund_id=(
                    self._provider_id(command.idempotency_key)
                    if outcome is not ExternalRefundStatus.FAILED
                    else None
                ),
                status=outcome,
                failure_code=(
                    "SANDBOX_REJECTED"
                    if outcome is ExternalRefundStatus.FAILED
                    else None
                ),
                failure_message=(
                    "支付沙箱模拟渠道拒绝"
                    if outcome is ExternalRefundStatus.FAILED
                    else None
                ),
            )
            self._by_key[command.idempotency_key] = (command, receipt)
            self._commands.append(command)
            if receipt.provider_refund_id is not None:
                self._by_provider_id[receipt.provider_refund_id] = receipt
            return receipt

    def get_refund(self, *, provider_refund_id: str) -> RefundReceipt:
        with self._lock:
            try:
                return self._by_provider_id[provider_refund_id]
            except KeyError as error:
                raise IntegrationRecordNotFoundError(provider_refund_id) from error

    def get_refund_by_idempotency_key(
        self, *, idempotency_key: str
    ) -> RefundReceipt:
        with self._lock:
            try:
                return self._by_key[idempotency_key][1]
            except KeyError as error:
                raise IntegrationRecordNotFoundError(idempotency_key) from error
