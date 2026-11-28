from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.state.schemas import SelfActivity, SelfIntention, SelfWorkspace
from app.world import validate_date_value


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class WorldEventCreateRequest(StrictModel):
    title: str = Field(min_length=1, max_length=120)
    start_at: str | None = Field(default=None, max_length=10)
    end_at: str | None = Field(default=None, max_length=10)
    time_precision: Literal["date", "month", "unknown"]
    timezone: str = Field(min_length=1, max_length=80)
    source_event_id: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validate_event_dates(self) -> WorldEventCreateRequest:
        if self.time_precision == "unknown":
            if self.start_at is not None or self.end_at is not None:
                raise ValueError("unknown precision cannot include dates")
            return self
        if self.start_at is None:
            raise ValueError("a start date is required for known precision")
        validate_date_value(self.start_at, self.time_precision)
        if self.end_at is not None:
            validate_date_value(self.end_at, self.time_precision)
            if self.end_at < self.start_at:
                raise ValueError("end_at must not precede start_at")
        return self


class WorldEventCorrectionRequest(StrictModel):
    revision: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=120)
    start_at: str | None = Field(default=None, max_length=10)
    end_at: str | None = Field(default=None, max_length=10)
    time_precision: Literal["date", "month", "unknown"]
    timezone: str = Field(min_length=1, max_length=80)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("title cannot be blank")
        return normalized

    @model_validator(mode="after")
    def validate_event_dates(self) -> WorldEventCorrectionRequest:
        if self.time_precision == "unknown":
            if self.start_at is not None or self.end_at is not None:
                raise ValueError("unknown precision cannot include dates")
            return self
        if self.start_at is None:
            raise ValueError("a start date is required for known precision")
        validate_date_value(self.start_at, self.time_precision)
        if self.end_at is not None:
            validate_date_value(self.end_at, self.time_precision)
            if self.end_at < self.start_at:
                raise ValueError("end_at must not precede start_at")
        return self


class WorldEventStatusChangeRequest(StrictModel):
    revision: int = Field(ge=1)
    status: Literal["planned", "ongoing", "completed", "cancelled", "unknown"]


class WorldEventEvidence(StrictModel):
    kind: Literal[
        "explicit_user_statement", "administrator_entry", "administrator_correction"
    ]
    source_event_id: str | None = Field(default=None, max_length=120)
    supersedes_event_id: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validate_correction_reference(self) -> WorldEventEvidence:
        if (self.kind == "administrator_correction") != (
            self.supersedes_event_id is not None
        ):
            raise ValueError("administrator corrections must identify the superseded event")
        return self


class WorldEventRecord(StrictModel):
    id: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=120)
    status: Literal["planned", "ongoing", "completed", "cancelled", "unknown"]
    start_at: str | None
    end_at: str | None
    time_precision: Literal["date", "month", "unknown"]
    timezone: str = Field(min_length=1, max_length=80)
    evidence: list[WorldEventEvidence]
    confidence: float = Field(ge=0, le=1)
    revision: int = Field(ge=1)
    superseded_by: str | None
    updated_at: str
    overdue: bool


class WorldEventListResponse(StrictModel):
    events: list[WorldEventRecord]


class SelfStateResponse(StrictModel):
    revision: int
    identity_id: str
    persona_version: str
    capabilities: list[str]
    active_intentions: list[SelfIntention]
    known_limitations: list[str]
    workspace: SelfWorkspace
    updated_at: str
    recent_verified_activities: list[SelfActivity]
