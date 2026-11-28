from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChatMessageRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    conversation_id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=16_000)

    @field_validator("text")
    @classmethod
    def reject_whitespace_only(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must contain non-whitespace characters")
        return value


class EnqueuedMessage(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    event_id: str
    message_id: str
    status: str


class ChatMessageItem(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    id: str
    role: str
    content: str
    created_at: str
    delivery_status: str
    event_id: str | None
    event_status: str | None
    error_code: str | None
    action_id: str | None
    feedback_kind: str | None


class ChatHistory(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    messages: list[ChatMessageItem]
    next_cursor: str | None


class ChatEventStatus(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    event_id: str
    status: str
    error_code: str | None
