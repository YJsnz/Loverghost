from __future__ import annotations

import os

from app.providers.base import ModelProvider
from app.providers.deepseek import DeepSeekProvider
from app.providers.mock import MockProvider
from app.settings import Settings


def create_model_provider(settings: Settings) -> ModelProvider:
    if settings.model.provider == "mock":
        return MockProvider()
    api_key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not api_key.strip():
        raise ValueError("DeepSeek is selected but DEEPSEEK_API_KEY is not set")
    model_id = settings.model.model_id
    if model_id is None:
        raise ValueError("DeepSeek is selected but DEEPSEEK_MODEL_ID is not set")
    if not settings.model.prices_verified:
        raise ValueError("DeepSeek is selected but price ceilings are not verified")
    return DeepSeekProvider(
        api_key=api_key,
        model_id=model_id,
        reasoning_effort=settings.model.reasoning_effort,
        timeout_seconds=settings.model.timeout_seconds,
        max_input_tokens=settings.model.max_input_tokens,
        input_price_micro_cny_per_million_tokens=(
            settings.model.input_price_micro_cny_per_million_tokens
        ),
        output_price_micro_cny_per_million_tokens=(
            settings.model.output_price_micro_cny_per_million_tokens
        ),
    )
