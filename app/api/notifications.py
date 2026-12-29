from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request
from pydantic import BaseModel, ConfigDict

from app.api.dependencies import UserId
from app.services.notifications import UserNotificationService

router = APIRouter(prefix="/api/notifications", tags=["notifications"])

NotificationId = Annotated[
    str,
    Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
]


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    notification_id: str
    notification_type: str
    title: str
    content: str
    ticket_no: str | None
    created_at: datetime
    read_at: datetime | None


class NotificationListResponse(BaseModel):
    notifications: list[NotificationResponse]
    unread_count: int


def get_service(request: Request) -> UserNotificationService:
    service = getattr(request.app.state, "notification_service", None)
    if service is None:
        raise RuntimeError("Notification service is not configured")
    return service


@router.get("", response_model=NotificationListResponse)
def list_notifications(
    request: Request,
    user_id: UserId,
    unread_only: Annotated[bool, Query()] = True,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> NotificationListResponse:
    service = get_service(request)
    notifications = service.list_notifications(
        user_id=user_id,
        unread_only=unread_only,
        limit=limit,
    )
    return NotificationListResponse(
        notifications=[
            NotificationResponse.model_validate(notification)
            for notification in notifications
        ],
        unread_count=service.unread_count(user_id=user_id),
    )


@router.post("/{notification_id}/read", response_model=NotificationResponse)
def mark_notification_read(
    request: Request,
    notification_id: NotificationId,
    user_id: UserId,
) -> NotificationResponse:
    notification = get_service(request).mark_read(
        user_id=user_id,
        notification_id=notification_id,
    )
    return NotificationResponse.model_validate(notification)
