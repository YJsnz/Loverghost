from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def isolate_tests_from_external_services(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent developer environment settings from enabling real integrations in tests."""
    for name in (
        "DEEPSEEK_API_KEY",
        "DEEPSEEK_MODEL_ID",
        "DEEPSEEK_INPUT_PRICE_MICRO_CNY_PER_MILLION_TOKENS",
        "DEEPSEEK_OUTPUT_PRICE_MICRO_CNY_PER_MILLION_TOKENS",
        "LIFEAGENT_REASONING_EFFORT",
        "LIFEAGENT_MODEL_PRICES_VERIFIED",
        "LIFEAGENT_AUTONOMY_ENABLED",
        "LIFEAGENT_AUTONOMY_ALLOWED_CATEGORIES",
        "LIFEAGENT_WECHAT_ENABLED",
        "LIFEAGENT_WECHAT_PROACTIVE_ENABLED",
        "LIFEAGENT_WEB_SEARCH_ENABLED",
        "BRAVE_SEARCH_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LIFEAGENT_PROVIDER", "mock")
