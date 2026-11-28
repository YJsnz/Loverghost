from __future__ import annotations

from app.providers.base import ModelRequest, ModelResult


class MockProvider:
    async def generate(self, request: ModelRequest) -> ModelResult:
        last_user_message = next(
            message for message in reversed(request.messages) if message.role == "user"
        )
        return ModelResult(
            text=f"[Mock 回复] 已收到：{last_user_message.content}",
            provider="mock",
            model="mock-v1",
            status="ok",
        )
