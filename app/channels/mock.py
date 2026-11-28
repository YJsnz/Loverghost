from __future__ import annotations

from app.channels.base import (
    DeliveryResult,
    InboundHandler,
    InboundMessage,
    OutboundMessage,
)


class MockChannel:
    def __init__(self) -> None:
        self.deliveries: dict[str, DeliveryResult] = {}
        self._on_inbound: InboundHandler | None = None

    async def start(self, on_inbound: InboundHandler) -> None:
        if self._on_inbound is not None:
            raise RuntimeError("mock channel is already started")
        self._on_inbound = on_inbound

    async def emit_inbound(self, message: InboundMessage) -> None:
        if self._on_inbound is None:
            raise RuntimeError("mock channel is not started")
        if message.channel != "mock":
            raise ValueError("mock channel only accepts mock inbound messages")
        await self._on_inbound(message)

    async def close(self) -> None:
        self._on_inbound = None

    async def send(
        self,
        message: OutboundMessage,
        idempotency_key: str,
    ) -> DeliveryResult:
        if not idempotency_key:
            raise ValueError("idempotency_key must not be empty")
        if idempotency_key not in self.deliveries:
            self.deliveries[idempotency_key] = DeliveryResult(
                status="sent",
                mode="mock",
                provider_message_id=f"mock:{message.message_id}",
            )
        return self.deliveries[idempotency_key]
