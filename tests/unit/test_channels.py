from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.channels.base import InboundMessage
from app.channels.mock import MockChannel


def _inbound_message(**overrides: object) -> InboundMessage:
    values: dict[str, object] = {
        "channel": "mock",
        "provider_event_id": "mock-event-1",
        "conversation_ref": "mock-conversation",
        "sender_ref": "synthetic-user",
        "occurred_at": datetime.now(timezone.utc),
        "text": "合成入站消息",
    }
    values.update(overrides)
    return InboundMessage.model_validate(values)


def test_inbound_message_requires_valid_fields_and_timezone() -> None:
    with pytest.raises(ValidationError):
        _inbound_message(occurred_at=datetime(2026, 1, 1))

    with pytest.raises(ValidationError):
        _inbound_message(unexpected="field")

    with pytest.raises(ValidationError):
        _inbound_message(text="   ")


def test_mock_channel_delivers_normalized_inbound_and_closes() -> None:
    channel = MockChannel()
    received: list[InboundMessage] = []

    async def run() -> None:
        async def handle(message: InboundMessage) -> None:
            received.append(message)

        with pytest.raises(RuntimeError, match="not started"):
            await channel.emit_inbound(_inbound_message())

        await channel.start(handle)
        message = _inbound_message()
        await channel.emit_inbound(message)
        assert received == [message]

        await channel.close()
        with pytest.raises(RuntimeError, match="not started"):
            await channel.emit_inbound(message)

    asyncio.run(run())


def test_mock_channel_does_not_claim_to_be_personal_wechat() -> None:
    channel = MockChannel()

    async def run() -> None:
        await channel.start(lambda _message: asyncio.sleep(0))
        with pytest.raises(ValueError, match="only accepts mock"):
            await channel.emit_inbound(
                _inbound_message(channel="personal_wechat")
            )

    asyncio.run(run())
