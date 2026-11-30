import asyncio
import io
import json
import pytest
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from urllib.error import HTTPError

from app.channels.base import OutboundMessage
from app.channels.mock import MockChannel
from app.providers.base import ChatMessage, ModelRequest
from app.providers.deepseek import (
    CHAT_COMPLETIONS_URL,
    DeepSeekCallError,
    DeepSeekProvider,
)
from app.providers.factory import create_model_provider
from app.providers.mock import MockProvider
from app.settings import Settings, load_settings


def test_mock_provider_is_explicit_and_deterministic() -> None:
    request = ModelRequest(
        request_id=uuid4(),
        purpose="chat",
        messages=[ChatMessage(role="user", content="你好")],
        max_output_tokens=100,
        deadline=datetime.now(timezone.utc),
    )

    result = asyncio.run(MockProvider().generate(request))

    assert result.provider == "mock"
    assert result.model == "mock-v1"
    assert result.text.startswith("[Mock 回复]")


def test_mock_channel_marks_delivery_as_mock_and_deduplicates() -> None:
    message = OutboundMessage(
        message_id=uuid4(),
        channel="web",
        target_ref="local-user",
        text="测试消息",
    )
    channel = MockChannel()

    first = asyncio.run(channel.send(message, "event-1"))
    second = asyncio.run(channel.send(message, "event-1"))

    assert first.mode == "mock"
    assert first.status == "sent"
    assert second == first
    assert len(channel.deliveries) == 1


def _model_request() -> ModelRequest:
    return ModelRequest(
        request_id=uuid4(),
        purpose="chat",
        messages=[
            ChatMessage(role="system", content="只回答最终答复，不请求工具。"),
            ChatMessage(role="user", content="合成测试问题"),
        ],
        max_output_tokens=64,
        deadline=datetime.now(timezone.utc) + timedelta(seconds=20),
    )


def _deepseek_provider(transport) -> DeepSeekProvider:
    return DeepSeekProvider(
        api_key="synthetic-api-key",
        model_id="deepseek-flash",
        reasoning_effort="low",
        timeout_seconds=10,
        max_input_tokens=6_000,
        input_price_micro_cny_per_million_tokens=2_200_000,
        output_price_micro_cny_per_million_tokens=9_000_000,
        transport=transport,
    )


def test_deepseek_provider_sends_low_effort_and_discards_reasoning_content() -> None:
    captured = {}
    payload = {
        "id": "synthetic-request-id",
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "这是合成的最终答复。",
                    "reasoning_content": "不得保存的合成推理内容",
                },
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 20,
            "completion_tokens": 8,
            "prompt_cache_hit_tokens": 5,
            "prompt_cache_miss_tokens": 15,
        },
    }

    def transport(request, timeout):
        captured["url"] = request.full_url
        captured["method"] = request.get_method()
        captured["auth"] = request.get_header("Authorization")
        captured["timeout"] = timeout
        captured["body"] = json.loads(request.data)
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    result = asyncio.run(_deepseek_provider(transport).generate(_model_request()))

    assert captured["url"] == CHAT_COMPLETIONS_URL
    assert captured["method"] == "POST"
    assert captured["auth"] == "Bearer synthetic-api-key"
    assert 0 < captured["timeout"] <= 10
    assert captured["body"]["model"] == "deepseek-flash"
    assert captured["body"]["reasoning_effort"] == "low"
    assert captured["body"]["stream"] is False
    assert "tools" not in captured["body"]
    assert result.text == "这是合成的最终答复。"
    assert "不得保存" not in result.text
    assert result.usage == {
        "prompt_tokens": 20,
        "completion_tokens": 8,
        "prompt_cache_hit_tokens": 5,
        "prompt_cache_miss_tokens": 15,
    }
    assert result.provider_request_id == "synthetic-request-id"


def test_deepseek_provider_sanitizes_http_errors_and_marks_uncertain_results() -> None:
    def unauthorized(_request, _timeout):
        raise HTTPError(
            CHAT_COMPLETIONS_URL,
            401,
            "synthetic secret response",
            None,
            io.BytesIO(b"synthetic secret response"),
        )

    with pytest.raises(DeepSeekCallError) as error:
        asyncio.run(_deepseek_provider(unauthorized).generate(_model_request()))
    assert error.value.code == "provider_auth_failed"
    assert error.value.uncertain is False
    assert "synthetic secret" not in str(error.value)
    assert "synthetic-api-key" not in str(error.value)

    def upstream_error(_request, _timeout):
        raise HTTPError(CHAT_COMPLETIONS_URL, 503, "hidden", None, io.BytesIO(b"hidden"))

    with pytest.raises(DeepSeekCallError) as error:
        asyncio.run(_deepseek_provider(upstream_error).generate(_model_request()))
    assert error.value.code == "provider_upstream_error"
    assert error.value.uncertain is True


def test_deepseek_provider_retries_rate_limit_and_rejects_incomplete_or_unmetered_output() -> None:
    def rate_limited(_request, _timeout):
        raise HTTPError(CHAT_COMPLETIONS_URL, 429, "limited", None, io.BytesIO(b"limited"))

    with pytest.raises(DeepSeekCallError) as error:
        asyncio.run(_deepseek_provider(rate_limited).generate(_model_request()))
    assert error.value.code == "provider_rate_limited"
    assert error.value.retryable is True

    for response in (
        {"choices": [{"message": {"content": "截断答复"}, "finish_reason": "length"}],
         "usage": {"prompt_tokens": 4, "completion_tokens": 64}},
        {"choices": [{"message": {"content": "没有 usage"}, "finish_reason": "stop"}]},
        {"not": "a completion"},
    ):
        def transport(_request, _timeout, response=response):
            return json.dumps(response).encode("utf-8")

        with pytest.raises(DeepSeekCallError) as error:
            asyncio.run(_deepseek_provider(transport).generate(_model_request()))
        assert error.value.uncertain is True


def test_deepseek_provider_preserves_usage_for_empty_completed_response() -> None:
    payload = {
        "choices": [
            {
                "message": {"role": "assistant", "content": "  "},
                "finish_reason": "stop",
            }
        ],
        "id": "synthetic-empty-response-id",
        "usage": {"prompt_tokens": 20, "completion_tokens": 8},
    }

    def transport(_request, _timeout):
        return json.dumps(payload).encode("utf-8")

    with pytest.raises(DeepSeekCallError) as error:
        asyncio.run(_deepseek_provider(transport).generate(_model_request()))

    assert error.value.code == "provider_empty_response"
    assert error.value.uncertain is False
    assert error.value.retryable is False
    assert error.value.provider_request_id == "synthetic-empty-response-id"
    assert error.value.usage == {
        "prompt_tokens": 20,
        "completion_tokens": 8,
        "prompt_cache_hit_tokens": 0,
        "prompt_cache_miss_tokens": 20,
    }


def test_deepseek_provider_blocks_oversized_context_before_network() -> None:
    called = False

    def transport(_request, _timeout):
        nonlocal called
        called = True
        return b"{}"

    provider = DeepSeekProvider(
        api_key="synthetic-api-key",
        model_id="deepseek-flash",
        reasoning_effort="low",
        timeout_seconds=10,
        max_input_tokens=100,
        input_price_micro_cny_per_million_tokens=2_200_000,
        output_price_micro_cny_per_million_tokens=9_000_000,
        transport=transport,
    )
    oversized = _model_request().model_copy(
        update={"messages": [ChatMessage(role="user", content="x" * 200)]}
    )

    with pytest.raises(DeepSeekCallError) as error:
        asyncio.run(provider.generate(oversized))
    assert error.value.code == "input_context_too_large"
    assert error.value.uncertain is False
    assert called is False


def test_deepseek_estimates_are_rounded_up_and_factory_keeps_mock_default(monkeypatch) -> None:
    provider = _deepseek_provider(lambda _request, _timeout: b"{}")
    assert provider.estimate_cost_micro(20, 8) == 116
    assert provider.estimate_cost_micro(1, 0) == 3
    assert isinstance(create_model_provider(load_settings()), MockProvider)

    values = load_settings().model_dump()
    values["model"].update(
        provider="deepseek",
        model_id="deepseek-flash",
        input_price_micro_cny_per_million_tokens=2_200_000,
        output_price_micro_cny_per_million_tokens=9_000_000,
        prices_verified=True,
    )
    settings = Settings.model_validate(values)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY"):
        create_model_provider(settings)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "synthetic-api-key")
    assert isinstance(create_model_provider(settings), DeepSeekProvider)
