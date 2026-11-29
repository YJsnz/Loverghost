from __future__ import annotations

from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ChatMessage(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=16_000)


class ModelRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    request_id: UUID
    purpose: str = Field(min_length=1, max_length=64)
    messages: list[ChatMessage] = Field(min_length=1)
    max_output_tokens: int = Field(gt=0, le=8_192)
    deadline: datetime
    response_format: Literal["text", "json_object"] = "text"
    schema_version: Literal[1] = 1

    @field_validator("deadline")
    @classmethod
    def require_aware_deadline(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("deadline must be timezone-aware")
        return value

    @model_validator(mode="after")
    def require_user_message(self) -> ModelRequest:
        if not any(message.role == "user" for message in self.messages):
            raise ValueError("request must contain a user message")
        return self


class ModelResult(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    text: str
    provider: str
    model: str
    status: Literal["ok", "failed"]
    usage: dict[str, int] = Field(default_factory=dict)
    provider_request_id: str | None = None


class ModelProvider(Protocol):
    async def generate(self, request: ModelRequest) -> ModelResult: ...
