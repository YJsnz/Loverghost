from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


class AdminSchema(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class BudgetSnapshot(AdminSchema):
    period_type: Literal["day", "month"]
    period_key: str
    limit_micro: int
    used_micro: int
    reserved_micro: int
    uncertain_micro: int


class AdminOverview(AdminSchema):
    status: Literal["ready", "degraded"]
    schema_version: int
    restore_quarantined: bool
    workers: dict[str, bool]
    budgets: list[BudgetSnapshot]
    events: dict[str, int]
    outbox: dict[str, int]
    tool_runs: dict[str, int]
    model_calls: dict[str, int]


class AuditRecord(AdminSchema):
    id: str
    actor: str
    operation: str
    object_type: str
    object_id: str | None
    correlation_id: str
    result: str
    created_at: str


class AuditList(AdminSchema):
    entries: list[AuditRecord]
