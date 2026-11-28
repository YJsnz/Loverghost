import asyncio
from datetime import datetime, timezone
from uuid import uuid4

from app.channels.base import OutboundMessage
from app.channels.mock import MockChannel
from app.providers.base import ChatMessage, ModelRequest
from app.providers.mock import MockProvider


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
