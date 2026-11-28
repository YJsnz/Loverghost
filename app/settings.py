from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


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


class ServerConfig(StrictConfig):
    host: str = Field(min_length=1)
    port: int = Field(ge=1, le=65_535)
    workers: Literal[1]


class ModelConfig(StrictConfig):
    provider: Literal["mock"]
    model_id: str | None
    timeout_seconds: int = Field(gt=0, le=300)
    max_retries: int = Field(ge=0, le=5)
    max_input_tokens: int = Field(gt=0)
    max_output_tokens: int = Field(gt=0)
    prices_verified: bool


class BudgetConfig(StrictConfig):
    currency: Literal["CNY"]
    daily_micro: int = Field(ge=0)
    monthly_micro: int = Field(ge=0)
    background_fraction: float = Field(ge=0, le=1)


class AutonomyConfig(StrictConfig):
    enabled: bool
    tick_seconds: int = Field(gt=0)
    quiet_start: str
    quiet_end: str
    max_nonessential_messages_daily: int = Field(ge=0)
    min_message_interval_minutes: int = Field(ge=0)
    notify_threshold: float = Field(ge=0, le=1)
    prepare_threshold: float = Field(ge=0, le=1)
    max_candidates: int = Field(ge=1, le=8)


class LearningConfig(StrictConfig):
    enabled: bool
    code_execution_enabled: bool
    max_tasks_daily: int = Field(ge=0)
    max_attempts_per_task: int = Field(ge=1)
    consolidation_local_time: str


class MemoryConfig(StrictConfig):
    max_hits: int = Field(ge=1, le=100)
    max_context_tokens: int = Field(gt=0)
    raw_chat_retention_days: int = Field(ge=0)


class RetentionConfig(StrictConfig):
    audit_days: int = Field(ge=0)
    backup_days: int = Field(ge=0)


class ChannelConfig(StrictConfig):
    web_enabled: bool
    wechat_enabled: bool


class Settings(StrictConfig):
    identity: IdentityConfig
    server: ServerConfig
    model: ModelConfig
    budget: BudgetConfig
    autonomy: AutonomyConfig
    learning: LearningConfig
    memory: MemoryConfig
    retention: RetentionConfig
    channels: ChannelConfig


def load_settings(path: str | Path = DEFAULT_SETTINGS_PATH) -> Settings:
    values = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(values, dict):
        raise ValueError("settings file must contain a YAML mapping")

    model_values = values.get("model")
    if not isinstance(model_values, dict):
        raise ValueError("settings file must contain a model mapping")
    provider = os.environ.get("LIFEAGENT_PROVIDER")
    if provider:
        values = dict(values)
        values["model"] = {**model_values, "provider": provider}
    return Settings.model_validate(values)
