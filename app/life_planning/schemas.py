from __future__ import annotations

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PlanningCandidate(BaseModel):
    """Untrusted model proposal; it becomes a plan only after user confirmation."""

    model_config = ConfigDict(strict=True, extra="forbid")

    entry_type: Literal["appointment", "task"]
    title: str = Field(min_length=1, max_length=120)
    starts_at: str | None = Field(default=None, max_length=64)
    due_at: str | None = Field(default=None, max_length=64)
    timezone_name: str = Field(min_length=1, max_length=80)
    location: str | None = Field(default=None, max_length=240)
    duration_minutes: int | None = Field(default=None, ge=1, le=1440)
    reminder_before_minutes: int | None = Field(default=None, ge=0, le=10080)
    time_unspecified: bool = False
    clarification_question: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_candidate(self) -> PlanningCandidate:
        try:
            ZoneInfo(self.timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("timezone_name must be a valid IANA timezone") from exc
        for field_name in ("starts_at", "due_at"):
            value = getattr(self, field_name)
            if value is None:
                continue
            try:
                parsed = datetime.fromisoformat(value)
            except ValueError as exc:
                raise ValueError(f"{field_name} must be an ISO timestamp") from exc
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                raise ValueError(f"{field_name} must include an explicit UTC offset")
            zone = ZoneInfo(self.timezone_name)
            local_time = parsed.astimezone(zone).replace(tzinfo=None)
            fold_zero_offset = local_time.replace(tzinfo=zone, fold=0).utcoffset()
            fold_one_offset = local_time.replace(tzinfo=zone, fold=1).utcoffset()
            if fold_zero_offset != fold_one_offset:
                raise ValueError(f"{field_name} is ambiguous in the selected timezone")
            zone_offset = local_time.replace(tzinfo=zone).utcoffset()
            if parsed.utcoffset() != zone_offset:
                raise ValueError(f"{field_name} offset does not match timezone_name")
        if self.entry_type == "appointment" and self.due_at is not None:
            raise ValueError("appointment candidates use starts_at, not due_at")
        if self.entry_type == "task" and self.starts_at is not None:
            raise ValueError("task candidates use due_at, not starts_at")
        if self.time_unspecified and (self.starts_at or self.due_at):
            raise ValueError("time_unspecified cannot include a timestamp")
        if self.entry_type == "appointment" and self.starts_at is None and not self.clarification_question:
            raise ValueError("an appointment without a start time needs a clarification question")
        if self.entry_type == "task" and self.due_at is None and not (
            self.time_unspecified or self.clarification_question
        ):
            raise ValueError("a task without a due time needs clarification or explicit no-time intent")
        if self.time_unspecified and self.clarification_question:
            raise ValueError("an explicitly untimed task cannot require clarification")
        return self

    @property
    def ready_to_confirm(self) -> bool:
        if self.clarification_question:
            return False
        if self.entry_type == "appointment":
            return self.starts_at is not None
        return self.due_at is not None or self.time_unspecified
