from __future__ import annotations

import json
import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


MemoryType = Literal[
    "working",
    "episodic",
    "semantic",
    "profile",
    "affective_context",
    "relationship",
    "prospective",
    "procedural",
    "self",
    "reflection",
]
MemoryStatus = Literal["proposed", "active", "superseded", "rejected", "deleted"]


def _validate_json_object(value: dict[str, Any]) -> dict[str, Any]:
    def visit(item: Any, depth: int) -> None:
        if depth > 5:
            raise ValueError("memory object is too deeply nested")
        if item is None or isinstance(item, (bool, str, int)):
            if isinstance(item, str) and len(item) > 1000:
                raise ValueError("memory text is too long")
            return
        if isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError("memory number must be finite")
            return
        if isinstance(item, list):
            if len(item) > 100:
                raise ValueError("memory list has too many items")
            for child in item:
                visit(child, depth + 1)
            return
        if isinstance(item, dict):
            if len(item) > 100 or any(not isinstance(key, str) or len(key) > 100 for key in item):
                raise ValueError("memory object keys are invalid")
            for child in item.values():
                visit(child, depth + 1)
            return
        raise ValueError("memory object must contain JSON values only")

    if not value:
        raise ValueError("memory object cannot be empty")
    visit(value, 0)
    if len(json.dumps(value, ensure_ascii=False, separators=(",", ":"))) > 4096:
        raise ValueError("memory object is too large")
    return value


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class MemoryCreateRequest(StrictModel):
    type: MemoryType
    subject: str = Field(min_length=1, max_length=120)
    predicate: str = Field(min_length=1, max_length=120)
    object: dict[str, Any]
    source_event_id: str | None = None
    importance: float = Field(default=0.5, ge=0, le=1)

    _validate_object = field_validator("object")(_validate_json_object)


class MemoryChangeRequest(StrictModel):
    revision: int = Field(ge=1)
    action: Literal["confirm", "reject", "correct"]
    object: dict[str, Any] | None = None

    @field_validator("object")
    @classmethod
    def validate_object(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return None if value is None else _validate_json_object(value)

    @model_validator(mode="after")
    def require_correction_object(self) -> MemoryChangeRequest:
        if (self.action == "correct") != (self.object is not None):
            raise ValueError("object is required only for corrections")
        return self


class MemoryRecord(StrictModel):
    id: str
    type: MemoryType
    subject: str
    predicate: str
    object: dict[str, Any]
    source_event_id: str | None
    evidence_event_ids: list[str] = Field(max_length=50)
    evidence_count: int = Field(ge=0)
    explicit: bool
    confidence: float
    importance: float
    valid_from: str | None
    valid_to: str | None
    expires_at: str | None
    status: MemoryStatus
    supersedes: str | None
    created_at: str
    updated_at: str
    revision: int


class MemoryListResponse(StrictModel):
    memories: list[MemoryRecord]


class MemoryConsolidationCandidate(StrictModel):
    primary: MemoryRecord
    candidate: MemoryRecord
    review_reason: str


class MemoryConsolidationCandidateList(StrictModel):
    candidates: list[MemoryConsolidationCandidate]


class MemoryMergeRequest(StrictModel):
    primary_revision: int = Field(ge=1)
    duplicate_memory_id: str = Field(min_length=1, max_length=80)
    duplicate_revision: int = Field(ge=1)
    confirm_same_meaning: Literal[True]


class MemoryMergeResponse(StrictModel):
    primary: MemoryRecord
    absorbed: MemoryRecord


class DeletionPreviewRequest(StrictModel):
    object_type: Literal["memory"]
    object_id: str = Field(min_length=1, max_length=80)
    include_sources: bool


class DeletionCounts(StrictModel):
    memories: int = Field(ge=0)
    source_events: int = Field(ge=0)
    messages: int = Field(ge=0)
    world_events: int = Field(ge=0)


class DeletionPreviewResponse(StrictModel):
    preview_token: str
    scope_hash: str
    expires_at: str
    counts: DeletionCounts
    include_sources: bool


class DeletionConfirmRequest(StrictModel):
    preview_token: str = Field(min_length=1, max_length=256)


class DeletionResultResponse(StrictModel):
    status: Literal["deleted"]
    counts: DeletionCounts
    scope_hash: str
