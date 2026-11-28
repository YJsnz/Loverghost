from __future__ import annotations

from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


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


class ChannelAdapter(Protocol):
    async def send(
        self,
        message: OutboundMessage,
        idempotency_key: str,
    ) -> DeliveryResult: ...
