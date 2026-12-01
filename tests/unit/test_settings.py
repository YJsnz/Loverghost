import pytest
from pydantic import ValidationError

from app.settings import Settings, load_settings


def test_default_settings_keep_external_actions_off() -> None:
    settings = load_settings()

    assert settings.model.provider == "mock"
    assert settings.model.reasoning_effort == "low"
    assert settings.model.input_price_micro_cny_per_million_tokens == 0
    assert settings.model.output_price_micro_cny_per_million_tokens == 0
    assert settings.model.prices_verified is False
    assert settings.autonomy.enabled is False
    assert settings.autonomy.allowed_categories == ["calendar_reminder"]
    assert settings.learning.enabled is False
    assert settings.learning.code_execution_enabled is False
    assert settings.memory.full_context_access_enabled is True
    assert settings.web_read.enabled is False
    assert settings.web_search.enabled is False
    assert settings.web_search.max_queries_daily == 1
    assert settings.web_search.max_queries_monthly == 20
    assert settings.commute.enabled is False
    assert settings.commute.timeout_seconds == 8
    assert settings.channels.wechat_enabled is False


def test_commute_requires_an_explicit_environment_override(monkeypatch) -> None:
    monkeypatch.delenv("LIFEAGENT_COMMUTE_ENABLED", raising=False)
    assert load_settings().commute.enabled is False

    monkeypatch.setenv("LIFEAGENT_COMMUTE_ENABLED", "true")
    assert load_settings().commute.enabled is True

    monkeypatch.setenv("LIFEAGENT_COMMUTE_ENABLED", "yes")
    with pytest.raises(ValueError, match="LIFEAGENT_COMMUTE_ENABLED"):
        load_settings()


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


def test_deepseek_requires_model_and_verified_price_ceilings(monkeypatch) -> None:
    monkeypatch.setenv("LIFEAGENT_PROVIDER", "deepseek")

    with pytest.raises(ValidationError):
        load_settings()

    monkeypatch.setenv("DEEPSEEK_MODEL_ID", "deepseek-flash")
    monkeypatch.setenv("DEEPSEEK_INPUT_PRICE_MICRO_CNY_PER_MILLION_TOKENS", "2200000")
    monkeypatch.setenv("DEEPSEEK_OUTPUT_PRICE_MICRO_CNY_PER_MILLION_TOKENS", "9000000")
    monkeypatch.setenv("LIFEAGENT_MODEL_PRICES_VERIFIED", "true")
    monkeypatch.setenv("LIFEAGENT_REASONING_EFFORT", "low")
    settings = load_settings()

    assert settings.model.provider == "deepseek"
    assert settings.model.model_id == "deepseek-flash"
    assert settings.model.reasoning_effort == "low"
    assert settings.model.prices_verified is True
    assert settings.model.input_price_micro_cny_per_million_tokens == 2_200_000
    assert settings.model.output_price_micro_cny_per_million_tokens == 9_000_000

    monkeypatch.setenv("LIFEAGENT_MODEL_PRICES_VERIFIED", "false")
    with pytest.raises(ValidationError):
        load_settings()


def test_deepseek_rejects_unknown_models_and_malformed_price_environment(monkeypatch) -> None:
    monkeypatch.setenv("LIFEAGENT_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_MODEL_ID", "unknown-model")
    monkeypatch.setenv("DEEPSEEK_INPUT_PRICE_MICRO_CNY_PER_MILLION_TOKENS", "1")
    monkeypatch.setenv("DEEPSEEK_OUTPUT_PRICE_MICRO_CNY_PER_MILLION_TOKENS", "1")
    monkeypatch.setenv("LIFEAGENT_MODEL_PRICES_VERIFIED", "true")

    with pytest.raises(ValidationError):
        load_settings()

    monkeypatch.setenv("DEEPSEEK_MODEL_ID", "deepseek-flash")
    monkeypatch.setenv("DEEPSEEK_INPUT_PRICE_MICRO_CNY_PER_MILLION_TOKENS", "not-a-number")
    with pytest.raises(ValueError, match="must be an integer"):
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

    values = load_settings().model_dump()
    values["learning"]["consolidation_local_time"] = "02:30Z"
    with pytest.raises(ValidationError):
        Settings.model_validate(values)


def test_public_web_read_limits_are_bounded_and_disabled_by_default() -> None:
    values = load_settings().model_dump()
    assert values["web_read"]["enabled"] is False
    values["web_read"]["max_response_bytes"] = 10_000_000
    with pytest.raises(ValidationError):
        Settings.model_validate(values)


def test_public_web_search_limits_are_bounded() -> None:
    values = load_settings().model_dump()
    values["web_search"]["max_queries_daily"] = 2
    with pytest.raises(ValidationError):
        Settings.model_validate(values)

    values = load_settings().model_dump()
    values["web_search"]["estimated_cost_micro_cny_per_query"] = 0
    with pytest.raises(ValidationError):
        Settings.model_validate(values)


def test_web_search_requires_an_explicit_boolean_environment_override(monkeypatch) -> None:
    monkeypatch.delenv("LIFEAGENT_WEB_SEARCH_ENABLED", raising=False)
    assert load_settings().web_search.enabled is False

    monkeypatch.setenv("LIFEAGENT_WEB_SEARCH_ENABLED", "true")
    assert load_settings().web_search.enabled is True

    monkeypatch.setenv("LIFEAGENT_WEB_SEARCH_ENABLED", "yes")
    with pytest.raises(ValueError, match="LIFEAGENT_WEB_SEARCH_ENABLED"):
        load_settings()
