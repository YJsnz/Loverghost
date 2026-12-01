from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AdminSchema(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class BudgetSnapshot(AdminSchema):
    period_type: Literal["day", "month"]
    period_key: str
    limit_micro: int
    effective_limit_micro: int
    used_micro: int
    reserved_micro: int
    uncertain_micro: int


class ManagementSnapshot(AdminSchema):
    runtime_seconds: int = Field(ge=0)
    active_memory_count: int = Field(ge=0)
    active_intention_count: int = Field(ge=0)
    model_provider: Literal["mock", "deepseek"]
    model_id: str = Field(min_length=1, max_length=120)
    autonomy_configured: bool
    autonomy_enabled: bool
    autonomy_worker_running: bool
    autonomy_worker_state: Literal["running", "stopped", "degraded"]
    autonomy_worker_last_error_code: Literal[
        "storage_error",
        "timeout",
        "local_io_error",
        "invalid_data",
        "upstream_error",
        "unexpected_error",
    ] | None
    autonomy_worker_last_error_at: str | None
    autonomy_worker_consecutive_failures: int = Field(ge=0)
    autonomy_worker_last_success_at: str | None
    autonomy_worker_start_count: int = Field(ge=0)
    autonomy_worker_total_ticks: int = Field(ge=0)
    autonomy_worker_tick_in_progress: bool
    autonomy_quarantined: bool
    learning_enabled: bool
    wechat_enabled: bool
    wechat_credentials_file_present: bool
    wechat_connected: bool
    wechat_proactive_enabled: bool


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
    management: ManagementSnapshot


class ResearchEndpointCheck(AdminSchema):
    state: Literal["not_checked", "disabled", "missing_key", "mock", "connected", "blocked"]
    error_code: str | None = Field(default=None, max_length=80)


class ResearchReadinessReport(AdminSchema):
    server_autonomy_enabled: bool
    server_research_allowed: bool
    personal_autonomy_enabled: bool
    personal_research_allowed: bool
    research_quota_available: bool
    learning_enabled: bool
    web_read_enabled: bool
    web_search_enabled: bool
    model_provider: Literal["mock", "deepseek"]
    model_id: str = Field(min_length=1, max_length=120)
    model_key_configured: bool
    model_endpoint: ResearchEndpointCheck
    source_endpoint: ResearchEndpointCheck
    search_key_configured: bool
    search_endpoint: ResearchEndpointCheck
    model_budget_available: bool
    live_background_research_ready: bool
    autonomous_source_discovery_ready: bool
    model_api_called: Literal[False] = False
    search_api_called: Literal[False] = False
    http_request_sent: Literal[False] = False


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
