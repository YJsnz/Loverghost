from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


DEFAULT_SETTINGS_PATH = Path(__file__).resolve().parents[1] / "config" / "defaults.yaml"


class StrictConfig(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class PersonaConfig(StrictConfig):
    curiosity: float = Field(ge=0, le=1)
    independent_judgment: float = Field(ge=0, le=1)
    humor: float = Field(ge=0, le=1)
    activity: float = Field(ge=0, le=1)


class IdentityConfig(StrictConfig):
    display_name: str = Field(min_length=1, max_length=80)
    locale: str
    timezone: str
    persona: PersonaConfig

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("identity timezone must be a valid IANA zone") from exc
        return value


class ServerConfig(StrictConfig):
    host: str = Field(min_length=1)
    port: int = Field(ge=1, le=65_535)
    workers: Literal[1]


class ModelConfig(StrictConfig):
    provider: Literal["mock", "deepseek"]
    model_id: str | None
    reasoning_effort: Literal["low", "high", "max"] = "low"
    timeout_seconds: int = Field(gt=0, le=300)
    max_retries: int = Field(ge=0, le=5)
    max_input_tokens: int = Field(gt=0, le=1_000_000)
    max_output_tokens: int = Field(gt=0, le=8_192)
    input_price_micro_cny_per_million_tokens: int = Field(ge=0)
    output_price_micro_cny_per_million_tokens: int = Field(ge=0)
    prices_verified: bool

    @model_validator(mode="after")
    def validate_provider_configuration(self) -> ModelConfig:
        if self.provider == "deepseek":
            if self.model_id not in {"deepseek-flash", "deepseek-v4-pro"}:
                raise ValueError("DeepSeek model_id must name a currently supported model")
            if not self.prices_verified:
                raise ValueError("DeepSeek requires verified price ceilings")
            if (
                self.input_price_micro_cny_per_million_tokens <= 0
                or self.output_price_micro_cny_per_million_tokens <= 0
            ):
                raise ValueError("DeepSeek requires positive input and output price ceilings")
        return self


class BudgetConfig(StrictConfig):
    currency: Literal["CNY"]
    daily_micro: int = Field(ge=0)
    monthly_micro: int = Field(ge=0)
    background_fraction: float = Field(ge=0, le=1)


class AutonomyConfig(StrictConfig):
    enabled: bool
    tick_seconds: int = Field(gt=0)
    allowed_categories: list[str] = Field(default_factory=list, max_length=32)
    quiet_start: str
    quiet_end: str
    max_nonessential_messages_daily: int = Field(ge=0, le=20)
    min_message_interval_minutes: int = Field(ge=0, le=10_080)
    notify_threshold: float = Field(ge=0, le=1)
    prepare_threshold: float = Field(ge=0, le=1)
    max_candidates: int = Field(ge=1, le=8)

    @field_validator("allowed_categories")
    @classmethod
    def validate_allowed_categories(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values) or any(
            re.fullmatch(r"[a-z][a-z0-9_.-]{0,79}", value) is None for value in values
        ):
            raise ValueError("autonomy categories must be unique safe identifiers")
        return values

    @field_validator("quiet_start", "quiet_end")
    @classmethod
    def validate_quiet_time(cls, value: str) -> str:
        from datetime import time

        try:
            parsed = time.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("quiet hours must use HH:MM") from exc
        if parsed.second or parsed.microsecond or parsed.tzinfo:
            raise ValueError("quiet hours must use local HH:MM without a timezone")
        return parsed.isoformat(timespec="minutes")


class LearningConfig(StrictConfig):
    enabled: bool
    code_execution_enabled: bool
    max_tasks_daily: int = Field(ge=0)
    max_attempts_per_task: int = Field(ge=1)
    consolidation_local_time: str

    @field_validator("consolidation_local_time")
    @classmethod
    def validate_consolidation_time(cls, value: str) -> str:
        from datetime import time

        try:
            parsed = time.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("consolidation_local_time must use HH:MM") from exc
        if parsed.second or parsed.microsecond or parsed.tzinfo is not None:
            raise ValueError("consolidation_local_time must use local HH:MM without a timezone")
        return parsed.isoformat(timespec="minutes")


class WebReadConfig(StrictConfig):
    enabled: bool
    timeout_seconds: int = Field(default=8, ge=1, le=30)
    max_response_bytes: int = Field(default=524_288, ge=1_024, le=2_097_152)
    max_redirects: int = Field(default=3, ge=0, le=5)
    max_reads_daily: int = Field(default=20, ge=0, le=100)


class WebSearchConfig(StrictConfig):
    enabled: bool = False
    provider: Literal["brave"] = "brave"
    timeout_seconds: int = Field(default=8, ge=1, le=30)
    max_response_bytes: int = Field(default=131_072, ge=1_024, le=524_288)
    max_queries_daily: int = Field(default=1, ge=0, le=1)
    max_queries_monthly: int = Field(default=20, ge=0, le=20)
    max_results: int = Field(default=3, ge=1, le=3)
    estimated_cost_micro_cny_per_query: int = Field(default=100_000, ge=1, le=500_000)


class CommuteConfig(StrictConfig):
    enabled: bool = False
    timeout_seconds: int = Field(default=8, ge=1, le=30)
    max_response_bytes: int = Field(default=131_072, ge=1_024, le=524_288)
    cache_ttl_seconds: int = Field(default=900, ge=60, le=3_600)
    max_queries_daily: int = Field(default=5, ge=0, le=20)
    max_queries_monthly: int = Field(default=50, ge=0, le=500)


class MemoryConfig(StrictConfig):
    max_hits: int = Field(ge=1, le=100)
    max_context_tokens: int = Field(gt=0)
    raw_chat_retention_days: int = Field(ge=0)
    full_context_access_enabled: bool = False


class RetentionConfig(StrictConfig):
    audit_days: int = Field(ge=0)
    backup_days: int = Field(ge=0)


class ChannelConfig(StrictConfig):
    wechat_proactive_enabled: bool = False
    web_enabled: bool
    wechat_enabled: bool


class Settings(StrictConfig):
    identity: IdentityConfig
    server: ServerConfig
    model: ModelConfig
    budget: BudgetConfig
    autonomy: AutonomyConfig
    learning: LearningConfig
    web_read: WebReadConfig
    web_search: WebSearchConfig
    commute: CommuteConfig
    memory: MemoryConfig
    retention: RetentionConfig
    channels: ChannelConfig

    @model_validator(mode="after")
    def validate_proactive_channel(self) -> "Settings":
        if self.channels.wechat_proactive_enabled and not self.channels.wechat_enabled:
            raise ValueError("WeChat proactive sending requires the WeChat channel to be enabled")
        return self


def load_settings(path: str | Path = DEFAULT_SETTINGS_PATH) -> Settings:
    values = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(values, dict):
        raise ValueError("settings file must contain a YAML mapping")

    model_values = values.get("model")
    if not isinstance(model_values, dict):
        raise ValueError("settings file must contain a model mapping")
    model_overrides: dict[str, object] = {}
    provider = os.environ.get("LIFEAGENT_PROVIDER")
    if provider:
        model_overrides["provider"] = provider.strip()
    model_id = os.environ.get("DEEPSEEK_MODEL_ID")
    if model_id and model_id.strip():
        model_overrides["model_id"] = model_id.strip()
    reasoning_effort = os.environ.get("LIFEAGENT_REASONING_EFFORT")
    if reasoning_effort:
        model_overrides["reasoning_effort"] = reasoning_effort.strip().lower()
    for env_name, config_name in (
        (
            "DEEPSEEK_INPUT_PRICE_MICRO_CNY_PER_MILLION_TOKENS",
            "input_price_micro_cny_per_million_tokens",
        ),
        (
            "DEEPSEEK_OUTPUT_PRICE_MICRO_CNY_PER_MILLION_TOKENS",
            "output_price_micro_cny_per_million_tokens",
        ),
    ):
        raw_value = os.environ.get(env_name)
        if raw_value is not None:
            try:
                model_overrides[config_name] = int(raw_value)
            except ValueError as exc:
                raise ValueError(f"{env_name} must be an integer") from exc
    prices_verified = os.environ.get("LIFEAGENT_MODEL_PRICES_VERIFIED")
    if prices_verified is not None:
        enabled_values = {"1": True, "true": True, "0": False, "false": False}
        normalized = prices_verified.strip().lower()
        if normalized not in enabled_values:
            raise ValueError("LIFEAGENT_MODEL_PRICES_VERIFIED must be true or false")
        model_overrides["prices_verified"] = enabled_values[normalized]
    if model_overrides:
        values = dict(values)
        values["model"] = {**model_values, **model_overrides}
    autonomy_overrides: dict[str, object] = {}
    autonomy_enabled = os.environ.get("LIFEAGENT_AUTONOMY_ENABLED")
    if autonomy_enabled is not None:
        enabled_values = {"1": True, "true": True, "0": False, "false": False}
        normalized = autonomy_enabled.strip().lower()
        if normalized not in enabled_values:
            raise ValueError("LIFEAGENT_AUTONOMY_ENABLED must be true or false")
        autonomy_overrides["enabled"] = enabled_values[normalized]
    allowed_categories = os.environ.get("LIFEAGENT_AUTONOMY_ALLOWED_CATEGORIES")
    if allowed_categories is not None:
        autonomy_overrides["allowed_categories"] = [
            item.strip() for item in allowed_categories.split(",") if item.strip()
        ]
    if autonomy_overrides:
        values = dict(values)
        autonomy_values = values.get("autonomy")
        if not isinstance(autonomy_values, dict):
            raise ValueError("settings file must contain an autonomy mapping")
        values["autonomy"] = {**autonomy_values, **autonomy_overrides}
    wechat_enabled = os.environ.get("LIFEAGENT_WECHAT_ENABLED")
    wechat_proactive_enabled = os.environ.get("LIFEAGENT_WECHAT_PROACTIVE_ENABLED")
    channel_overrides: dict[str, object] = {}
    for env_name, raw_value in (
        ("LIFEAGENT_WECHAT_ENABLED", wechat_enabled),
        ("LIFEAGENT_WECHAT_PROACTIVE_ENABLED", wechat_proactive_enabled),
    ):
        if raw_value is None:
            continue
        enabled_values = {"1": True, "true": True, "0": False, "false": False}
        normalized = raw_value.strip().lower()
        if normalized not in enabled_values:
            raise ValueError(f"{env_name} must be true or false")
        channel_overrides[
            "wechat_enabled" if env_name == "LIFEAGENT_WECHAT_ENABLED" else "wechat_proactive_enabled"
        ] = enabled_values[normalized]
    if channel_overrides:
        values = dict(values)
        channel_values = values.get("channels")
        if not isinstance(channel_values, dict):
            raise ValueError("settings file must contain a channels mapping")
        values["channels"] = {**channel_values, **channel_overrides}
    web_search_enabled = os.environ.get("LIFEAGENT_WEB_SEARCH_ENABLED")
    if web_search_enabled is not None:
        enabled_values = {"1": True, "true": True, "0": False, "false": False}
        normalized = web_search_enabled.strip().lower()
        if normalized not in enabled_values:
            raise ValueError("LIFEAGENT_WEB_SEARCH_ENABLED must be true or false")
        values = dict(values)
        search_values = values.get("web_search")
        if not isinstance(search_values, dict):
            raise ValueError("settings file must contain a web_search mapping")
        values["web_search"] = {**search_values, "enabled": enabled_values[normalized]}
    commute_enabled = os.environ.get("LIFEAGENT_COMMUTE_ENABLED")
    if commute_enabled is not None:
        enabled_values = {"1": True, "true": True, "0": False, "false": False}
        normalized = commute_enabled.strip().lower()
        if normalized not in enabled_values:
            raise ValueError("LIFEAGENT_COMMUTE_ENABLED must be true or false")
        values = dict(values)
        commute_values = values.get("commute")
        if not isinstance(commute_values, dict):
            raise ValueError("settings file must contain a commute mapping")
        values["commute"] = {**commute_values, "enabled": enabled_values[normalized]}
    return Settings.model_validate(values)
