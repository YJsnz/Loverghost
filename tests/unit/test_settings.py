import pytest
from pydantic import ValidationError

from app.settings import Settings, load_settings


def test_default_settings_keep_external_actions_off() -> None:
    settings = load_settings()

    assert settings.model.provider == "mock"
    assert settings.model.prices_verified is False
    assert settings.autonomy.enabled is False
    assert settings.learning.enabled is False
    assert settings.learning.code_execution_enabled is False
    assert settings.channels.wechat_enabled is False


def test_settings_reject_unknown_fields() -> None:
    values = load_settings().model_dump()
    values["unrecognized"] = True

    with pytest.raises(ValidationError):
        Settings.model_validate(values)


def test_unimplemented_real_provider_cannot_be_selected(monkeypatch) -> None:
    monkeypatch.setenv("LIFEAGENT_PROVIDER", "deepseek")

    with pytest.raises(ValidationError):
        load_settings()
