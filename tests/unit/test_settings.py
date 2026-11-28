import pytest
from pydantic import ValidationError

from app.settings import Settings, load_settings


def test_default_settings_keep_external_actions_off() -> None:
    settings = load_settings()

    assert settings.model.provider == "mock"
    assert settings.model.prices_verified is False
    assert settings.autonomy.enabled is False
    assert settings.autonomy.allowed_categories == []
    assert settings.learning.enabled is False
    assert settings.learning.code_execution_enabled is False
    assert settings.web_read.enabled is False
    assert settings.channels.wechat_enabled is False


def test_wechat_channel_requires_an_explicit_environment_override(monkeypatch) -> None:
    monkeypatch.delenv("LIFEAGENT_WECHAT_ENABLED", raising=False)
    assert load_settings().channels.wechat_enabled is False

    monkeypatch.setenv("LIFEAGENT_WECHAT_ENABLED", "1")
    assert load_settings().channels.wechat_enabled is True

    monkeypatch.setenv("LIFEAGENT_WECHAT_ENABLED", "false")
    assert load_settings().channels.wechat_enabled is False

    monkeypatch.setenv("LIFEAGENT_WECHAT_ENABLED", "yes")
    with pytest.raises(ValueError, match="LIFEAGENT_WECHAT_ENABLED"):
        load_settings()


def test_settings_reject_unknown_fields() -> None:
    values = load_settings().model_dump()
    values["unrecognized"] = True

    with pytest.raises(ValidationError):
        Settings.model_validate(values)


def test_unimplemented_real_provider_cannot_be_selected(monkeypatch) -> None:
    monkeypatch.setenv("LIFEAGENT_PROVIDER", "deepseek")

    with pytest.raises(ValidationError):
        load_settings()


def test_autonomy_categories_and_local_time_configuration_are_strict() -> None:
    values = load_settings().model_dump()
    values["autonomy"]["allowed_categories"] = ["intention_reminder", "intention_reminder"]
    with pytest.raises(ValidationError):
        Settings.model_validate(values)

    values = load_settings().model_dump()
    values["autonomy"]["allowed_categories"] = ["intention_reminder"]
    values["autonomy"]["quiet_start"] = "23:00Z"
    with pytest.raises(ValidationError):
        Settings.model_validate(values)

    values = load_settings().model_dump()
    values["identity"]["timezone"] = "Not/AZone"
    with pytest.raises(ValidationError):
        Settings.model_validate(values)


def test_public_web_read_limits_are_bounded_and_disabled_by_default() -> None:
    values = load_settings().model_dump()
    assert values["web_read"]["enabled"] is False
    values["web_read"]["max_response_bytes"] = 10_000_000
    with pytest.raises(ValidationError):
        Settings.model_validate(values)
