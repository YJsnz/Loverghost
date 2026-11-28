from __future__ import annotations

from pathlib import Path

import yaml

from app.main import create_app


def test_auth_openapi_contract_matches_registered_routes() -> None:
    contract_path = Path(__file__).resolve().parents[2] / "spec" / "openapi.yaml"
    contract = yaml.safe_load(contract_path.read_text(encoding="utf-8"))
    implementation = create_app().openapi()

    for path, method in (
        ("/v1/auth/login", "post"),
        ("/v1/auth/session", "get"),
        ("/v1/auth/logout", "post"),
        ("/v1/chat/messages", "get"),
        ("/v1/chat/messages", "post"),
        ("/v1/chat/events/{event_id}", "get"),
        ("/v1/memories", "get"),
        ("/v1/memories", "post"),
        ("/v1/memories/{memory_id}", "patch"),
        ("/v1/deletions/preview", "post"),
        ("/v1/deletions/confirm", "post"),
        ("/v1/state", "get"),
        ("/v1/world/events", "get"),
        ("/v1/world/events", "post"),
        ("/v1/world/events/{event_id}", "patch"),
        ("/v1/intentions", "get"),
        ("/v1/intentions", "post"),
        ("/v1/intentions/{id}/transition", "post"),
        ("/v1/feedback", "post"),
    ):
        assert method in contract["paths"][path]
        assert method in implementation["paths"][path]

    assert contract["paths"]["/v1/auth/login"]["post"]["security"] == []
    logout_parameters = contract["paths"]["/v1/auth/logout"]["post"]["parameters"]
    assert any(
        parameter["name"] == "X-CSRF-Token" and parameter["required"]
        for parameter in logout_parameters
    )
    assert "SessionResponse" in contract["components"]["schemas"]
    assert "ChatHistory" in contract["components"]["schemas"]
    assert "ChatEventStatus" in contract["components"]["schemas"]
    assert "MemoryRecord" in contract["components"]["schemas"]
    assert "DeletionPreviewResponse" in contract["components"]["schemas"]
    assert "WorldEventRecord" in contract["components"]["schemas"]
    assert "SelfStateResponse" in contract["components"]["schemas"]
    assert "IntentionRecord" in contract["components"]["schemas"]
    assert "IntentionListResponse" in contract["components"]["schemas"]
    assert "FeedbackRecord" in contract["components"]["schemas"]
    assert any(
        parameter["name"] == "X-CSRF-Token"
        for parameter in contract["paths"]["/v1/deletions/confirm"]["post"]["parameters"]
    )
    for path, method in (
        ("/v1/intentions", "post"),
        ("/v1/intentions/{id}/transition", "post"),
        ("/v1/feedback", "post"),
    ):
        assert any(
            parameter["name"] == "X-CSRF-Token" and parameter["required"]
            for parameter in contract["paths"][path][method]["parameters"]
        )
