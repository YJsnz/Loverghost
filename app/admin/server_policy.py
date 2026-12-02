from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.autonomy.preferences import _cancel_withdrawn_outbox, get_autonomy_profile
from app.channels.weixin import WeixinError, load_credentials
from app.memory.store import utc_text
from app.settings import Settings


SERVER_POLICY_KEY = "admin.server_policy.v1"
ServerCategory = Literal[
    "cognitive_research",
    "cognitive_share",
    "learning_practice",
    "world_followup",
    "intention_reminder",
    "memory_consolidation",
    "conversation_followup",
    "calendar_reminder",
    "weekly_digest",
]


class _StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class ServerPolicy(_StrictModel):
    full_context_access_enabled: bool = False
    autonomy_enabled: bool = False
    allowed_categories: list[ServerCategory] = Field(default_factory=list, max_length=9)
    max_nonessential_messages_daily: int = Field(ge=0, le=20)
    minimum_interval_minutes: int = Field(ge=0, le=10_080)
    quiet_start: str = Field(default="22:30", pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    quiet_end: str = Field(default="08:00", pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    learning_enabled: bool = False
    max_learning_tasks_daily: int = Field(ge=0, le=20)
    web_read_enabled: bool = False
    max_web_reads_daily: int = Field(ge=0, le=100)
    web_search_enabled: bool = False
    max_search_queries_daily: int = Field(ge=0, le=1)
    max_search_queries_monthly: int = Field(ge=0, le=20)
    wechat_enabled: bool = False
    wechat_proactive_enabled: bool = False
    daily_model_budget_micro: int = Field(ge=0, le=15_000_000)
    monthly_model_budget_micro: int = Field(ge=0, le=15_000_000)

    @field_validator("allowed_categories")
    @classmethod
    def unique_categories(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("server policy categories must be unique")
        return values

    @model_validator(mode="after")
    def validate_gates(self) -> "ServerPolicy":
        if self.daily_model_budget_micro > self.monthly_model_budget_micro:
            raise ValueError("daily model budget cannot exceed monthly model budget")
        if self.wechat_proactive_enabled and not self.wechat_enabled:
            raise ValueError("proactive WeChat requires the server WeChat channel")
        return self


class ServerPolicyCapabilities(_StrictModel):
    wechat_credentials_available: bool
    brave_search_key_available: bool


class ServerPolicyUpdate(_StrictModel):
    revision: int = Field(ge=0)
    policy: ServerPolicy


class ServerPolicySnapshot(_StrictModel):
    revision: int = Field(ge=0)
    state: Literal["default", "configured"]
    policy: ServerPolicy
    capabilities: ServerPolicyCapabilities
    cancelled_pending_count: int = Field(default=0, ge=0)


class ServerPolicyConflict(RuntimeError):
    pass


class ServerPolicyViolation(ValueError):
    def __init__(self, code: str, message: str, *, status_code: int = 409) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def _default_policy(settings: Settings) -> ServerPolicy:
    return ServerPolicy(
        full_context_access_enabled=settings.memory.full_context_access_enabled,
        autonomy_enabled=settings.autonomy.enabled,
        allowed_categories=list(settings.autonomy.allowed_categories),
        max_nonessential_messages_daily=settings.autonomy.max_nonessential_messages_daily,
        minimum_interval_minutes=settings.autonomy.min_message_interval_minutes,
        quiet_start=settings.autonomy.quiet_start,
        quiet_end=settings.autonomy.quiet_end,
        learning_enabled=settings.learning.enabled,
        max_learning_tasks_daily=settings.learning.max_tasks_daily,
        web_read_enabled=settings.web_read.enabled,
        max_web_reads_daily=settings.web_read.max_reads_daily,
        web_search_enabled=settings.web_search.enabled,
        max_search_queries_daily=settings.web_search.max_queries_daily,
        max_search_queries_monthly=settings.web_search.max_queries_monthly,
        wechat_enabled=settings.channels.wechat_enabled,
        wechat_proactive_enabled=settings.channels.wechat_proactive_enabled,
        daily_model_budget_micro=settings.budget.daily_micro,
        monthly_model_budget_micro=settings.budget.monthly_micro,
    )


def _read_policy(
    connection: sqlite3.Connection, settings: Settings
) -> tuple[int, ServerPolicy, Literal["default", "configured"]]:
    row = connection.execute(
        "SELECT revision,value_json FROM settings WHERE key=?", (SERVER_POLICY_KEY,)
    ).fetchone()
    if row is None:
        return 0, _default_policy(settings), "default"
    payload = json.loads(row["value_json"])
    if not isinstance(payload, dict) or payload.get("version") != 1:
        raise ValueError("stored server policy has an unsupported version")
    policy_payload = payload.get("policy")
    if not isinstance(policy_payload, dict):
        raise ValueError("stored server policy payload is invalid")
    if "full_context_access_enabled" not in policy_payload:
        policy_payload = {
            **policy_payload,
            "full_context_access_enabled": settings.memory.full_context_access_enabled,
        }
    return (
        int(row["revision"]),
        ServerPolicy.model_validate(policy_payload),
        "configured",
    )


def read_server_policy(
    connection: sqlite3.Connection,
    *,
    settings: Settings,
    capabilities: ServerPolicyCapabilities,
) -> ServerPolicySnapshot:
    revision, policy, state = _read_policy(connection, settings)
    return ServerPolicySnapshot(
        revision=revision,
        state=state,
        policy=policy,
        capabilities=capabilities,
    )


def validate_server_policy_dependencies(
    policy: ServerPolicy, *, capabilities: ServerPolicyCapabilities
) -> None:
    if policy.wechat_enabled and not capabilities.wechat_credentials_available:
        raise ServerPolicyViolation(
            "wechat_credentials_missing", "个人微信尚未在服务器完成绑定，不能启用通道。"
        )
    if policy.web_search_enabled and not capabilities.brave_search_key_available:
        raise ServerPolicyViolation(
            "brave_search_key_missing", "服务器未配置 Brave Search 密钥，不能启用联网搜索。"
        )


def server_policy_capabilities(
    *, wechat_credentials_path: str | os.PathLike[str] | None
) -> ServerPolicyCapabilities:
    wechat_available = False
    if wechat_credentials_path is not None:
        try:
            load_credentials(wechat_credentials_path)
            wechat_available = True
        except (WeixinError, OSError, ValueError):
            pass
    return ServerPolicyCapabilities(
        wechat_credentials_available=wechat_available,
        brave_search_key_available=bool(os.environ.get("BRAVE_SEARCH_API_KEY", "").strip()),
    )


def apply_server_policy(settings: Settings, policy: ServerPolicy) -> None:
    values = settings.model_dump()
    values["autonomy"].update(
        {
            "enabled": policy.autonomy_enabled,
            "allowed_categories": policy.allowed_categories,
            "max_nonessential_messages_daily": policy.max_nonessential_messages_daily,
            "min_message_interval_minutes": policy.minimum_interval_minutes,
            "quiet_start": policy.quiet_start,
            "quiet_end": policy.quiet_end,
        }
    )
    values["learning"].update(
        {"enabled": policy.learning_enabled, "max_tasks_daily": policy.max_learning_tasks_daily}
    )
    values["web_read"].update(
        {"enabled": policy.web_read_enabled, "max_reads_daily": policy.max_web_reads_daily}
    )
    values["web_search"].update(
        {
            "enabled": policy.web_search_enabled,
            "max_queries_daily": policy.max_search_queries_daily,
            "max_queries_monthly": policy.max_search_queries_monthly,
        }
    )
    values["channels"].update(
        {
            "wechat_enabled": policy.wechat_enabled,
            "wechat_proactive_enabled": policy.wechat_proactive_enabled,
        }
    )
    values["budget"].update(
        {"daily_micro": policy.daily_model_budget_micro, "monthly_micro": policy.monthly_model_budget_micro}
    )
    values["memory"].update({"full_context_access_enabled": policy.full_context_access_enabled})
    updated = Settings.model_validate(values)
    for name in ("autonomy", "learning", "web_read", "web_search", "channels", "budget", "memory"):
        setattr(settings, name, getattr(updated, name))


def update_server_policy(
    connection: sqlite3.Connection,
    *,
    update: ServerPolicyUpdate,
    settings: Settings,
    capabilities: ServerPolicyCapabilities,
    now: datetime,
) -> ServerPolicySnapshot:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("server policy updates require an aware timestamp")
    connection.execute("BEGIN IMMEDIATE")
    try:
        revision, current, state = _read_policy(connection, settings)
        if update.revision != revision:
            raise ServerPolicyConflict("server policy revision changed")
        validate_server_policy_dependencies(update.policy, capabilities=capabilities)
        if update.policy == current:
            connection.commit()
            return ServerPolicySnapshot(
                revision=revision,
                state=state,
                policy=current,
                capabilities=capabilities,
            )
        timestamp = utc_text(now)
        next_revision = revision + 1
        connection.execute(
            "INSERT INTO settings(key,value_json,revision,updated_at) VALUES (?,?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,"
            "revision=excluded.revision,updated_at=excluded.updated_at",
            (
                SERVER_POLICY_KEY,
                json.dumps(
                    {"version": 1, "policy": update.policy.model_dump()},
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ),
                next_revision,
                timestamp,
            ),
        )
        previous_profile = get_autonomy_profile(connection, settings=settings)
        cancelled = _cancel_withdrawn_outbox(
            connection,
            previous=previous_profile.profile,
            updated=previous_profile.profile,
            now=timestamp,
            cancel_all=True,
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                str(uuid4()),
                "admin",
                "server_policy.updated",
                "server_policy",
                SERVER_POLICY_KEY,
                str(uuid4()),
                "success",
                timestamp,
            ),
        )
        connection.commit()
        return ServerPolicySnapshot(
            revision=next_revision,
            state="configured",
            policy=update.policy,
            capabilities=capabilities,
            cancelled_pending_count=cancelled,
        )
    except Exception:
        connection.rollback()
        raise
