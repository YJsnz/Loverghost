from __future__ import annotations

import asyncio
import json
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.providers.base import ModelRequest, ModelResult


CHAT_COMPLETIONS_URL = "https://api.deepseek.com/chat/completions"
MAX_RESPONSE_BYTES = 1_048_576
MICRO_CNY_PER_MILLION = 1_000_000


class DeepSeekCallError(RuntimeError):
    """A sanitized provider failure; never includes request, response, or key data."""

    def __init__(
        self,
        code: str,
        *,
        uncertain: bool,
        retryable: bool = False,
        usage: dict[str, int] | None = None,
        provider_request_id: str | None = None,
    ) -> None:
        super().__init__(code)
        self.code = code
        self.uncertain = uncertain
        self.retryable = retryable
        self.usage = usage
        self.provider_request_id = provider_request_id


HttpTransport = Callable[[Request, float], bytes]


def _urlopen_bytes(request: Request, timeout: float) -> bytes:
    with urlopen(request, timeout=timeout) as response:
        body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("provider_response_too_large")
    return body


def _nonnegative_int(value: object) -> bool:
    return type(value) is int and value >= 0


class DeepSeekProvider:
    provider = "deepseek"

    def __init__(
        self,
        *,
        api_key: str,
        model_id: str,
        reasoning_effort: str,
        timeout_seconds: int,
        max_input_tokens: int,
        input_price_micro_cny_per_million_tokens: int,
        output_price_micro_cny_per_million_tokens: int,
        transport: HttpTransport | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ValueError("DEEPSEEK_API_KEY must be set in the process environment")
        if model_id not in {"deepseek-flash", "deepseek-v4-pro"}:
            raise ValueError("DeepSeek model_id is not currently supported")
        if reasoning_effort not in {"low", "high", "max"}:
            raise ValueError("DeepSeek reasoning effort is invalid")
        if timeout_seconds <= 0:
            raise ValueError("DeepSeek timeout must be positive")
        if max_input_tokens <= 0:
            raise ValueError("DeepSeek input token limit must be positive")
        if (
            input_price_micro_cny_per_million_tokens <= 0
            or output_price_micro_cny_per_million_tokens <= 0
        ):
            raise ValueError("DeepSeek price ceilings must be positive")
        self._api_key = api_key.strip()
        self.model_id = model_id
        self.reasoning_effort = reasoning_effort
        self.timeout_seconds = timeout_seconds
        self.max_input_tokens = max_input_tokens
        self.input_price_micro_cny_per_million_tokens = (
            input_price_micro_cny_per_million_tokens
        )
        self.output_price_micro_cny_per_million_tokens = (
            output_price_micro_cny_per_million_tokens
        )
        self._transport = transport or _urlopen_bytes
        self.price_version = (
            f"cny-mtok-i{input_price_micro_cny_per_million_tokens}"
            f"-o{output_price_micro_cny_per_million_tokens}"
        )

    def estimate_cost_micro(self, input_tokens: int, output_tokens: int) -> int:
        if input_tokens < 0 or output_tokens < 0:
            raise ValueError("token estimates must be non-negative")
        numerator = (
            input_tokens * self.input_price_micro_cny_per_million_tokens
            + output_tokens * self.output_price_micro_cny_per_million_tokens
        )
        return (numerator + MICRO_CNY_PER_MILLION - 1) // MICRO_CNY_PER_MILLION

    def cost_for_usage_micro(self, usage: dict[str, int]) -> int:
        prompt_tokens = usage.get("prompt_tokens")
        completion_tokens = usage.get("completion_tokens")
        if not _nonnegative_int(prompt_tokens) or not _nonnegative_int(completion_tokens):
            raise ValueError("provider usage is incomplete")
        # Price all prompt tokens at the configured peak cache-miss ceiling.
        return self.estimate_cost_micro(prompt_tokens, completion_tokens)

    def _build_request(self, request: ModelRequest) -> Request:
        body = {
            "model": self.model_id,
            "messages": [message.model_dump() for message in request.messages],
            "max_tokens": request.max_output_tokens,
            "reasoning_effort": self.reasoning_effort,
            "stream": False,
        }
        if request.response_format == "json_object":
            body["response_format"] = {"type": "json_object"}
        return Request(
            CHAT_COMPLETIONS_URL,
            data=json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )

    async def generate(self, request: ModelRequest) -> ModelResult:
        timeout = max(0.1, self.timeout_seconds - 0.5)
        conservative_input_bytes = sum(
            len(message.content.encode("utf-8")) + 16 for message in request.messages
        )
        if conservative_input_bytes > self.max_input_tokens:
            raise DeepSeekCallError("input_context_too_large", uncertain=False)
        http_request = self._build_request(request)
        try:
            response_body = await asyncio.to_thread(self._transport, http_request, timeout)
        except HTTPError as exc:
            status_code = exc.code
            exc.close()
            if status_code == 429:
                raise DeepSeekCallError(
                    "provider_rate_limited", uncertain=False, retryable=True
                ) from None
            if status_code in {401, 403}:
                raise DeepSeekCallError("provider_auth_failed", uncertain=False) from None
            if 400 <= status_code < 500:
                raise DeepSeekCallError("provider_request_rejected", uncertain=False) from None
            raise DeepSeekCallError("provider_upstream_error", uncertain=True) from None
        except TimeoutError:
            raise DeepSeekCallError("provider_timeout", uncertain=True) from None
        except URLError:
            raise DeepSeekCallError("provider_unavailable", uncertain=True) from None
        except ValueError as exc:
            if str(exc) == "provider_response_too_large":
                raise DeepSeekCallError("provider_response_too_large", uncertain=True) from None
            raise DeepSeekCallError("provider_transport_error", uncertain=True) from None
        except Exception:
            raise DeepSeekCallError("provider_transport_error", uncertain=True) from None

        if not isinstance(response_body, bytes) or len(response_body) > MAX_RESPONSE_BYTES:
            raise DeepSeekCallError("provider_response_too_large", uncertain=True)
        try:
            response = json.loads(response_body)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise DeepSeekCallError("provider_invalid_response", uncertain=True) from None
        if not isinstance(response, dict):
            raise DeepSeekCallError("provider_invalid_response", uncertain=True)
        choices = response.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise DeepSeekCallError("provider_invalid_response", uncertain=True)
        choice = choices[0]
        message = choice.get("message")
        if not isinstance(message, dict):
            raise DeepSeekCallError("provider_invalid_response", uncertain=True)
        usage = response.get("usage")
        if not isinstance(usage, dict):
            raise DeepSeekCallError("provider_usage_missing", uncertain=True)
        prompt_tokens = usage.get("prompt_tokens")
        completion_tokens = usage.get("completion_tokens")
        if not _nonnegative_int(prompt_tokens) or not _nonnegative_int(completion_tokens):
            raise DeepSeekCallError("provider_usage_invalid", uncertain=True)
        hit_tokens = usage.get("prompt_cache_hit_tokens")
        miss_tokens = usage.get("prompt_cache_miss_tokens")
        if (
            _nonnegative_int(hit_tokens)
            and _nonnegative_int(miss_tokens)
            and hit_tokens + miss_tokens == prompt_tokens
        ):
            cache_usage = {
                "prompt_cache_hit_tokens": hit_tokens,
                "prompt_cache_miss_tokens": miss_tokens,
            }
        else:
            cache_usage = {
                "prompt_cache_hit_tokens": 0,
                "prompt_cache_miss_tokens": prompt_tokens,
            }
        request_id = response.get("id")
        if request_id is not None and (
            not isinstance(request_id, str) or len(request_id) > 200
        ):
            raise DeepSeekCallError("provider_invalid_response", uncertain=True)
        result_usage = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            **cache_usage,
        }
        finish_reason = choice.get("finish_reason")
        if finish_reason != "stop":
            raise DeepSeekCallError(
                "provider_output_limit" if finish_reason == "length" else "provider_incomplete_response",
                uncertain=True,
                usage=result_usage,
                provider_request_id=request_id,
            )
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise DeepSeekCallError(
                "provider_empty_response",
                uncertain=False,
                usage=result_usage,
                provider_request_id=request_id,
            )
        return ModelResult(
            text=content,
            provider=self.provider,
            model=self.model_id,
            status="ok",
            usage=result_usage,
            provider_request_id=request_id,
        )
