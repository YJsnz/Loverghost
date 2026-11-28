from __future__ import annotations

from datetime import date
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator

from app.world_schemas import StrictModel


def _validate_date(value: str) -> str:
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("日期必须使用 YYYY-MM-DD")
    return value


def _validate_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:
        raise ValueError("必须使用有效的 IANA 时区") from exc
    return value


class LifeRecordCreateRequest(StrictModel):
    entry_date: str = Field(min_length=10, max_length=10)
    timezone: str = Field(min_length=1, max_length=80)
    title: str = Field(default="", max_length=120)
    content: str = Field(min_length=1, max_length=2000)
    conversation_use_enabled: bool = False

    @field_validator("entry_date")
    @classmethod
    def validate_entry_date(cls, value: str) -> str:
        return _validate_date(value)

    @field_validator("timezone")
    @classmethod
    def validate_entry_timezone(cls, value: str) -> str:
        return _validate_timezone(value)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        return value.strip()

    @field_validator("content")
    @classmethod
    def normalize_content(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("记录内容不能为空")
        return normalized


class LifeRecordUpdateRequest(LifeRecordCreateRequest):
    revision: int = Field(ge=1)
    conversation_use_enabled: bool | None = None


class LifeRecordRecord(StrictModel):
    id: str = Field(min_length=1, max_length=120)
    entry_date: str
    timezone: str
    title: str
    content: str
    conversation_use_enabled: bool
    revision: int = Field(ge=1)
    created_at: str
    updated_at: str


class LifeRecordListResponse(StrictModel):
    records: list[LifeRecordRecord] = Field(max_length=100)


class LifeRecordDeleteResponse(StrictModel):
    id: str = Field(min_length=1, max_length=120)
    deleted: bool

