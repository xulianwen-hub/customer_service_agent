from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

CONVERSATION_ID_PATTERN = r"^[A-Za-z0-9_-]{1,48}$"


class ChatRequest(BaseModel):
    """A new customer message in an existing or new conversation."""

    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = Field(
        default=None, pattern=CONVERSATION_ID_PATTERN
    )

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        message = value.strip()
        if not message:
            raise ValueError("message must not be blank")
        return message


class ConfirmationRequest(BaseModel):
    """The customer's answer to a pending confirmation."""

    conversation_id: str = Field(pattern=CONVERSATION_ID_PATTERN)
    answer: Literal["confirm", "cancel"]


class ChatResponse(BaseModel):
    """The result of one completed or paused graph run."""

    conversation_id: str
    status: Literal["completed", "awaiting_confirmation"]
    reply: str = ""
    confirmation: dict[str, Any] | None = None


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail
