from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InboundMessage(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    channel: Literal["mock", "personal_wechat"]
    provider_event_id: str = Field(min_length=1, max_length=256)
    conversation_ref: str = Field(min_length=1, max_length=256)
    sender_ref: str = Field(min_length=1, max_length=256)
    occurred_at: datetime
    text: str = Field(min_length=1, max_length=16_000)

    @field_validator("occurred_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("occurred_at must be timezone-aware")
        return value

    @field_validator("text")
    @classmethod
    def reject_whitespace_only(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must contain non-whitespace characters")
        return value


class OutboundMessage(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    message_id: UUID
    channel: str = Field(min_length=1, max_length=64)
    target_ref: str = Field(min_length=1, max_length=256)
    text: str = Field(min_length=1, max_length=16_000)


class DeliveryResult(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    status: Literal["sent", "failed", "unknown"]
    mode: Literal["mock", "real"]
    provider_message_id: str | None = None
    error_code: str | None = None


InboundHandler = Callable[[InboundMessage], Awaitable[None]]


class ChannelAdapter(Protocol):
    async def start(self, on_inbound: InboundHandler) -> None: ...

    async def send(
        self,
        message: OutboundMessage,
        idempotency_key: str,
    ) -> DeliveryResult: ...

    async def close(self) -> None: ...
