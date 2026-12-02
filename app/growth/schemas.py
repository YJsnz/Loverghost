from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictSchema(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class PublicSourceReadRequest(StrictSchema):
    url: str = Field(min_length=1, max_length=2048)


class PublicSourceRecord(StrictSchema):
    id: str
    url: str
    title: str
    excerpt: str
    sha256: str
    fetched_at: str
    evidence_id: str
    published_date: str | None = None


class PublicSourceList(StrictSchema):
    sources: list[PublicSourceRecord]


class GrowthCapabilities(StrictSchema):
    public_read_enabled: bool
    learning_enabled: bool
    generated_code_execution_enabled: Literal[False]
    skill_runtime_enabled: Literal[False]


class ToolRunRecord(StrictSchema):
    id: str
    tool_name: str
    status: str
    error_code: str | None
    source_title: str | None
    started_at: str
    finished_at: str | None


class ToolRunList(StrictSchema):
    runs: list[ToolRunRecord]


class LearningTaskCreateRequest(StrictSchema):
    goal: str = Field(min_length=1, max_length=500)
    goal_value: float = Field(ge=0, le=1)
    knowledge_gap: float = Field(ge=0, le=1)
    loss_previous: float = Field(default=0, ge=0, le=1)
    loss_recent: float = Field(default=0, ge=0, le=1)
    estimated_cost_micro: int = Field(default=0, ge=0, le=10_000_000)


class LearningTaskRecord(StrictSchema):
    id: str
    goal: str
    status: str
    attempts: int
    goal_value: float
    knowledge_gap: float
    loss_previous: float
    loss_recent: float
    estimated_cost_micro: int
    selected_score: float | None
    paused_reason: str | None
    created_at: str
    started_at: str | None


class LearningTaskList(StrictSchema):
    tasks: list[LearningTaskRecord]


class LearningSelection(StrictSchema):
    task: LearningTaskRecord | None
    available_budget_micro: int


class LearningAttemptRequest(StrictSchema):
    tool_run_id: str = Field(min_length=1, max_length=120)


class SkillCreateRequest(StrictSchema):
    skill_id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    dsl: Literal["safe_text_excerpt.v1"]
    max_chars: int = Field(ge=1, le=3000)

    @field_validator("skill_id")
    @classmethod
    def validate_skill_id(cls, value: str) -> str:
        if re.fullmatch(r"[a-z][a-z0-9_.-]{0,79}", value) is None:
            raise ValueError("invalid skill identifier")
        return value


class SkillRecord(StrictSchema):
    skill_id: str
    version: int
    name: str
    status: str
    dsl: str
    max_chars: int
    implementation_hash: str
    evaluation: dict[str, object] | None
    approval_id: str | None
    created_at: str
    practice_count: int = Field(default=0, ge=0)
    practice_success_rate: float | None = Field(default=None, ge=0, le=1)


class SkillList(StrictSchema):
    skills: list[SkillRecord]


class SkillEvaluation(StrictSchema):
    skill_id: str
    version: int
    status: str
    cases: int
    passed: int
    success_rate: float
    security_passed: int
    execution_enabled: Literal[False]


class SkillPreviewRequest(StrictSchema):
    text: str = Field(max_length=12000)


class SkillPreviewResponse(StrictSchema):
    skill_id: str
    version: int
    preview: str = Field(max_length=3000)
    input_chars: int = Field(ge=0, le=12000)
    output_chars: int = Field(ge=0, le=3000)
    execution_enabled: Literal[False]


class SkillPracticeRequest(StrictSchema):
    input_text: str = Field(max_length=12000)
    expected_output: str = Field(max_length=3000)


class SkillPracticeResponse(StrictSchema):
    skill_id: str
    version: int
    practice_id: str
    output: str = Field(max_length=3000)
    passed: bool
    input_chars: int = Field(ge=0, le=12000)
    output_chars: int = Field(ge=0, le=3000)
    practice_count: int = Field(ge=1)
    practice_success_rate: float = Field(ge=0, le=1)
    raw_content_persisted: Literal[False]
    execution_enabled: Literal[False]


class SkillRollbackRequest(StrictSchema):
    version: int = Field(ge=1)
