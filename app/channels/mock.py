from __future__ import annotations

from app.channels.base import DeliveryResult, OutboundMessage


class MockChannel:
    def __init__(self) -> None:
        self.deliveries: dict[str, DeliveryResult] = {}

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
