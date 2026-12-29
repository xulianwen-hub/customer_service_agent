from collections import defaultdict
from dataclasses import dataclass
from threading import Lock

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.models import AfterSalesTicket, HandoffRequest, OutboxEvent


@dataclass(slots=True)
class _HttpMetric:
    count: int = 0
    duration_sum: float = 0.0


class MetricsRegistry:
    """Thread-safe in-process Prometheus text metrics registry."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._requests: dict[tuple[str, str, int], _HttpMetric] = defaultdict(
            _HttpMetric
        )

    def record_http(
        self,
        *,
        method: str,
        path: str,
        status_code: int,
        duration_seconds: float,
    ) -> None:
        with self._lock:
            metric = self._requests[(method, path, status_code)]
            metric.count += 1
            metric.duration_sum += duration_seconds

    def render(
        self,
        *,
        session_factory: sessionmaker[Session] | None = None,
    ) -> str:
        lines = [
            "# HELP shopcare_http_requests_total HTTP requests processed by the API.",
            "# TYPE shopcare_http_requests_total counter",
        ]
        with self._lock:
            items = sorted(self._requests.items())
        for (method, path, status_code), metric in items:
            labels = (
                f'method="{method}",path="{path}",status="{status_code}"'
            )
            lines.append(
                f"shopcare_http_requests_total{{{labels}}} {metric.count}"
            )
            lines.append(
                "shopcare_http_request_duration_seconds_sum"
                f"{{{labels}}} {metric.duration_sum:.6f}"
            )
            lines.append(
                "shopcare_http_request_duration_seconds_count"
                f"{{{labels}}} {metric.count}"
            )
        if session_factory is not None:
            lines.extend(_database_metrics(session_factory))
        return "\n".join(lines) + "\n"


def _database_metrics(session_factory: sessionmaker[Session]) -> list[str]:
    lines = [
        "# HELP shopcare_return_tickets Current return tickets by status.",
        "# TYPE shopcare_return_tickets gauge",
    ]
    with session_factory() as session:
        ticket_rows = session.execute(
            select(AfterSalesTicket.status, func.count())
            .group_by(AfterSalesTicket.status)
            .order_by(AfterSalesTicket.status)
        ).all()
        outbox_rows = session.execute(
            select(OutboxEvent.status, func.count())
            .group_by(OutboxEvent.status)
            .order_by(OutboxEvent.status)
        ).all()
        handoff_rows = session.execute(
            select(HandoffRequest.status, func.count())
            .group_by(HandoffRequest.status)
            .order_by(HandoffRequest.status)
        ).all()
    for status, count in ticket_rows:
        lines.append(f'shopcare_return_tickets{{status="{status}"}} {count}')
    lines.extend(
        [
            "# HELP shopcare_outbox_events Outbox events by delivery status.",
            "# TYPE shopcare_outbox_events gauge",
        ]
    )
    for status, count in outbox_rows:
        lines.append(f'shopcare_outbox_events{{status="{status}"}} {count}')
    lines.extend(
        [
            "# HELP shopcare_handoff_requests Handoff requests by status.",
            "# TYPE shopcare_handoff_requests gauge",
        ]
    )
    for status, count in handoff_rows:
        lines.append(f'shopcare_handoff_requests{{status="{status}"}} {count}')
    return lines
