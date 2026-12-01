from __future__ import annotations

import json

from app.providers.base import ModelRequest, ModelResult


class MockProvider:
    async def generate(self, request: ModelRequest) -> ModelResult:
        last_user_message = next(
            message for message in reversed(request.messages) if message.role == "user"
        )
        if request.purpose == "cognition":
            data=json.loads(last_user_message.content)
            return ModelResult(text=json.dumps({"summary":"Mock 研究流程演练，不代表真实理解结论。",
                "evidence_ids":[data["evidence_id"]],"open_questions":[],"next_action":"wait",
                "share_text":None},ensure_ascii=False),
                provider="mock",model="mock-v1",status="ok")
        text = f"[Mock 回复] 已收到：{last_user_message.content}"
        if request.response_format == "json_object":
            text = json.dumps(
                {"reply": text, "affect": {"tone": "neutral"}},
                ensure_ascii=False,
                separators=(",", ":"),
            )
        return ModelResult(
            text=text,
            provider="mock",
            model="mock-v1",
            status="ok",
        )
