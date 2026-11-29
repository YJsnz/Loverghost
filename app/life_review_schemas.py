from __future__ import annotations

from datetime import date
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from app.world_schemas import StrictModel


LifeReviewSource = Literal[
    "world_events", "intentions", "verified_activities", "status_history", "user_records"
]


class LifeReviewRequest(StrictModel):
    start_date: str = Field(min_length=10, max_length=10)
    end_date: str = Field(min_length=10, max_length=10)
    timezone: str = Field(min_length=1, max_length=80)
    sources: list[LifeReviewSource] = Field(min_length=1, max_length=5)

    @field_validator("start_date", "end_date")
    @classmethod
    def validate_iso_date(cls, value: str) -> str:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError("日期必须使用 YYYY-MM-DD")
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("必须使用有效的 IANA 时区") from exc
        return value

    @field_validator("sources")
    @classmethod
    def validate_unique_sources(cls, value: list[LifeReviewSource]) -> list[LifeReviewSource]:
        if len(set(value)) != len(value):
            raise ValueError("数据来源不能重复")
        return value

    @model_validator(mode="after")
    def validate_window(self) -> LifeReviewRequest:
        start = date.fromisoformat(self.start_date)
        end = date.fromisoformat(self.end_date)
        if end < start:
            raise ValueError("结束日期不能早于开始日期")
        if (end - start).days > 30:
            raise ValueError("单次回顾最多覆盖 31 天")
        return self


class LifeReviewFact(StrictModel):
    fact_id: str = Field(min_length=1, max_length=200)
    category: Literal["schedule", "intention", "verified_activity", "status_change", "user_record"]
    summary: str = Field(min_length=1, max_length=2400)
    occurred_at: str | None
    source_type: Literal["world_event", "intention", "tool_run", "life_record"]
    source_id: str = Field(min_length=1, max_length=120)
    evidence_ids: list[str] = Field(max_length=32)


class LifeReviewSuggestion(StrictModel):
    suggestion_id: str = Field(min_length=1, max_length=120)
    kind: Literal["schedule_check", "intention_follow_up"]
    text: str = Field(min_length=1, max_length=500)
    source_ids: list[str] = Field(min_length=1, max_length=300)


class LifeReviewOverviewMetric(StrictModel):
    category: Literal["schedule", "intention", "verified_activity", "user_record"]
    status_code: str | None = Field(default=None, max_length=40)
    label: str = Field(min_length=1, max_length=80)
    count: int = Field(ge=1, le=300)
    source_ids: list[str] = Field(min_length=1, max_length=300)


class LifeReviewTimelineSource(StrictModel):
    source_type: Literal["world_event", "intention"]
    source_id: str = Field(min_length=1, max_length=120)


class LifeReviewStatusTimelineDay(StrictModel):
    date: str = Field(min_length=10, max_length=10)
    baseline_observations: int = Field(ge=0, le=300)
    created: int = Field(ge=0, le=300)
    changed: int = Field(ge=0, le=300)
    sources: list[LifeReviewTimelineSource] = Field(min_length=1, max_length=300)


class LifeReviewIntentionPeriod(StrictModel):
    start_date: str = Field(min_length=10, max_length=10)
    end_date: str = Field(min_length=10, max_length=10)
    history_available: bool
    created_count: int | None = Field(default=None, ge=0, le=300)
    created_source_ids: list[str] = Field(default_factory=list, max_length=300)
    status_changed_count: int | None = Field(default=None, ge=0, le=300)
    status_changed_source_ids: list[str] = Field(default_factory=list, max_length=300)
    marked_complete_count: int | None = Field(default=None, ge=0, le=300)
    marked_complete_source_ids: list[str] = Field(default_factory=list, max_length=300)


class LifeReviewIntentionPeriodComparison(StrictModel):
    period_days: int = Field(ge=1, le=31)
    current_period: LifeReviewIntentionPeriod
    previous_period: LifeReviewIntentionPeriod


class LifeReviewDailyRecordPeriod(StrictModel):
    start_date: str = Field(min_length=10, max_length=10)
    end_date: str = Field(min_length=10, max_length=10)
    history_available: bool
    record_count: int | None = Field(default=None, ge=0, le=300)
    record_day_count: int | None = Field(default=None, ge=0, le=31)
    source_ids: list[str] = Field(default_factory=list, max_length=300)


class LifeReviewDailyRecordComparison(StrictModel):
    period_days: int = Field(ge=1, le=31)
    current_period: LifeReviewDailyRecordPeriod
    previous_period: LifeReviewDailyRecordPeriod


class LifeReviewIntentionProgress(StrictModel):
    created_count: int = Field(ge=0, le=300)
    created_source_ids: list[str] = Field(max_length=300)
    status_changed_count: int | None = Field(default=None, ge=0, le=300)
    status_changed_source_ids: list[str] = Field(default_factory=list, max_length=300)
    marked_complete_count: int | None = Field(default=None, ge=0, le=300)
    marked_complete_source_ids: list[str] = Field(default_factory=list, max_length=300)
    currently_open_count: int = Field(ge=0, le=300)
    currently_open_source_ids: list[str] = Field(max_length=300)
    period_comparison: LifeReviewIntentionPeriodComparison | None


class LifeReviewOverview(StrictModel):
    sources: list[LifeReviewSource] = Field(min_length=1, max_length=5)
    metrics: list[LifeReviewOverviewMetric] = Field(max_length=20)
    status_timeline: list[LifeReviewStatusTimelineDay] = Field(default_factory=list, max_length=31)
    intention_progress: LifeReviewIntentionProgress | None
    daily_record_comparison: LifeReviewDailyRecordComparison | None


class LifeReviewResponse(StrictModel):
    start_date: str
    end_date: str
    timezone: str
    generated_at: str
    method: Literal["deterministic_rules"]
    overview: LifeReviewOverview
    facts: list[LifeReviewFact] = Field(max_length=300)
    suggestions: list[LifeReviewSuggestion] = Field(max_length=20)
    limitations: list[str] = Field(max_length=10)
