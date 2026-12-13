from uuid import uuid4

from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock
from app.models import HandoffRequest
from app.schemas.commerce import HandoffRequestResult


class HandoffService:
    def __init__(self, session_factory: sessionmaker[Session], clock: Clock) -> None:
        self._session_factory = session_factory
        self._clock = clock

    def create_handoff(
        self, *, user_id: str, thread_id: str, reason: str
    ) -> HandoffRequestResult:
        """Record a request for a human agent to take over a conversation."""
        if not reason.strip():
            raise ValueError("Handoff reason must not be blank")
        now = self._clock.now()
        with self._session_factory() as session:
            request = HandoffRequest(
                request_id=str(uuid4()),
                request_no=f"H{now:%Y%m%d%H%M%S}{uuid4().hex[:8].upper()}",
                user_id=user_id,
                thread_id=thread_id,
                reason=reason.strip(),
                status="PENDING",
                created_at=now,
            )
            session.add(request)
            session.commit()
            return HandoffRequestResult(
                request_id=request.request_id,
                request_no=request.request_no,
                status=request.status,
                created_at=request.created_at,
            )
