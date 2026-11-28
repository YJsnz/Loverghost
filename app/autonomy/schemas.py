from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class IntentionCreateRequest(StrictModel):
    title: str = Field(min_length=1, max_length=240)
    goal: str = Field(min_length=1, max_length=1000)
    scope: dict[str, Any] = Field(max_length=32)
    due_at: str | None = Field(default=None, max_length=40)
    expires_at: str | None = Field(default=None, max_length=40)
    priority: int = Field(default=0, ge=0, le=5)

    @field_validator("due_at", "expires_at")
    @classmethod
    def aware_timestamp(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("时间必须包含时区")
        return value


class IntentionUpdateRequest(StrictModel):
    revision: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=240)
    goal: str = Field(min_length=1, max_length=1000)
    due_at: str | None = Field(default=None, max_length=40)
    expires_at: str | None = Field(default=None, max_length=40)
    priority: int = Field(ge=0, le=5)

    @field_validator("due_at", "expires_at")
    @classmethod
    def aware_timestamp(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("时间必须包含时区")
        return value


class IntentionTransitionRequest(StrictModel):
    revision: int = Field(ge=1)
    action: Literal["start", "pause", "resume", "complete", "cancel"]


class IntentionRecord(StrictModel):
    id: str = Field(min_length=1, max_length=120)
    title: str
    origin: str
    goal: str
    scope: dict[str, Any]
    priority: int = Field(ge=0, le=5)
    status: Literal[
        "proposed", "ready", "running", "waiting", "blocked", "succeeded",
        "failed", "paused", "cancelled", "expired",
    ]
    due_at: str | None
    next_run_at: str | None
    expires_at: str | None
    attempts: int = Field(ge=0)
    max_attempts: int = Field(ge=1)
    evidence: list[dict[str, Any]]
    revision: int = Field(ge=1)
    created_at: str
    updated_at: str


class IntentionListResponse(StrictModel):
    intentions: list[IntentionRecord]


class FeedbackCreateRequest(StrictModel):
    action_id: str = Field(min_length=1, max_length=120)
    kind: Literal["helpful", "irrelevant", "disturbing", "stop"]


class FeedbackRecord(StrictModel):
    id: str
    action_id: str
    kind: Literal["helpful", "irrelevant", "disturbing", "stop"]
    created_at: str
