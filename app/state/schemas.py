from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictStateModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


def _aware_timestamp(value: str) -> str:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include a timezone")
    return value


class SelfViewpoint(StrictStateModel):
    claim: str = Field(min_length=1, max_length=500)
    evidence_ids: list[str] = Field(max_length=20)
    counter_evidence_ids: list[str] = Field(max_length=20)
    confidence: float = Field(ge=0, le=1)
    as_of: str = Field(min_length=20, max_length=40)

    @field_validator("as_of")
    @classmethod
    def validate_as_of(cls, value: str) -> str:
        return _aware_timestamp(value)


class SelfWorkspace(StrictStateModel):
    focus_topics: list[str] = Field(max_length=32)
    open_questions: list[str] = Field(max_length=32)
    pending_intentions: list[str] = Field(max_length=32)
    viewpoints: list[SelfViewpoint] = Field(max_length=32)
    last_event_id: str | None = Field(default=None, max_length=120)


class SelfIntention(StrictStateModel):
    id: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=240)
    goal: str = Field(min_length=1, max_length=1000)
    status: Literal[
        "proposed",
        "ready",
        "running",
        "waiting",
        "blocked",
        "succeeded",
        "failed",
        "paused",
        "cancelled",
        "expired",
    ]
    due_at: str | None = Field(default=None, max_length=40)
    next_run_at: str | None = Field(default=None, max_length=40)
    revision: int = Field(ge=1)

    @field_validator("due_at", "next_run_at")
    @classmethod
    def validate_optional_timestamp(cls, value: str | None) -> str | None:
        return None if value is None else _aware_timestamp(value)


class SelfSnapshot(StrictStateModel):
    identity_id: str = Field(min_length=1, max_length=80)
    persona_version: str = Field(min_length=1, max_length=80)
    capabilities: list[str] = Field(max_length=64)
    known_limitations: list[str] = Field(max_length=64)
    workspace: SelfWorkspace
    updated_at: str = Field(min_length=20, max_length=40)

    @field_validator("updated_at")
    @classmethod
    def validate_updated_at(cls, value: str) -> str:
        return _aware_timestamp(value)


class SelfActivity(StrictStateModel):
    activity_id: str = Field(min_length=1, max_length=120)
    tool_name: str = Field(min_length=1, max_length=120)
    tool_version: str = Field(min_length=1, max_length=80)
    evidence_ids: list[str] = Field(min_length=1, max_length=20)
    verified_at: str = Field(min_length=20, max_length=40)

    @field_validator("verified_at")
    @classmethod
    def validate_verified_at(cls, value: str) -> str:
        return _aware_timestamp(value)
