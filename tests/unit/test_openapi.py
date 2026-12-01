from __future__ import annotations

from pathlib import Path

import yaml

from app.main import create_app


def test_auth_openapi_contract_matches_registered_routes() -> None:
    contract_path = Path(__file__).resolve().parents[2] / "spec" / "openapi.yaml"
    contract = yaml.safe_load(contract_path.read_text(encoding="utf-8"))
    implementation = create_app().openapi()
    methods = {"get", "post", "put", "patch", "delete", "options", "head", "trace"}
    contract_routes = {
        (path, method)
        for path, operations in contract["paths"].items()
        for method in operations
        if method in methods
    }
    implementation_routes = {
        (path, method)
        for path, operations in implementation["paths"].items()
        for method in operations
        if method in methods
    }
    assert contract_routes == implementation_routes

    for path, method in (
        ("/v1/auth/login", "post"),
        ("/v1/auth/session", "get"),
        ("/v1/auth/logout", "post"),
        ("/readyz", "get"),
        ("/v1/admin/overview", "get"),
        ("/v1/admin/server-policy", "get"),
        ("/v1/admin/server-policy", "put"),
        ("/v1/admin/research-readiness/check", "post"),
        ("/v1/admin/autonomy-profile", "get"),
        ("/v1/admin/autonomy-profile", "put"),
        ("/v1/admin/audit", "get"),
        ("/v1/admin/export", "get"),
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
        ("/v1/world/events/{event_id}", "put"),
        ("/v1/world/events/{event_id}", "patch"),
        ("/v1/life-review", "post"),
        ("/v1/life-records", "get"),
        ("/v1/life-records", "post"),
        ("/v1/life-records/{record_id}", "get"),
        ("/v1/life-records/{record_id}", "put"),
        ("/v1/life-records/{record_id}", "delete"),
        ("/v1/intentions", "get"),
        ("/v1/intentions", "post"),
        ("/v1/intentions/{id}", "get"),
        ("/v1/intentions/{id}", "put"),
        ("/v1/intentions/{id}/transition", "post"),
        ("/v1/feedback", "post"),
        ("/v1/cognition/research", "post"),
        ("/v1/cognition/research/{research_id}/cancel", "post"),
        ("/v1/growth/capabilities", "get"),
        ("/v1/sources", "get"),
        ("/v1/sources/read", "post"),
        ("/v1/sources/{source_id}", "delete"),
        ("/v1/tool-runs", "get"),
        ("/v1/learning/tasks", "get"),
        ("/v1/learning/tasks", "post"),
        ("/v1/learning/next", "get"),
        ("/v1/learning/tasks/{task_id}/start", "post"),
        ("/v1/learning/tasks/{task_id}/pause", "post"),
        ("/v1/learning/tasks/{task_id}/resume", "post"),
        ("/v1/learning/tasks/{task_id}/attempts", "post"),
        ("/v1/skills", "get"),
        ("/v1/skills", "post"),
        ("/v1/skills/{skill_id}/{version}/preview", "post"),
        ("/v1/skills/{skill_id}/{version}/evaluate", "post"),
        ("/v1/skills/{skill_id}/{version}/approve", "post"),
        ("/v1/skills/{skill_id}/{version}/activate", "post"),
        ("/v1/skills/{skill_id}/rollback", "post"),
        ("/v1/skills/{skill_id}/{version}/execute", "post"),
        ("/v1/cognition/research", "post"),
        ("/v1/cognition/research/{research_id}/cancel", "post"),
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
    memory_record = contract["components"]["schemas"]["MemoryRecord"]
    assert memory_record["properties"]["evidence_event_ids"]["maxItems"] == 50
    assert "evidence_count" in memory_record["required"]
    assert "DeletionPreviewResponse" in contract["components"]["schemas"]
    assert "WorldEventRecord" in contract["components"]["schemas"]
    assert "SelfStateResponse" in contract["components"]["schemas"]
    assert "IntentionRecord" in contract["components"]["schemas"]
    assert "IntentionListResponse" in contract["components"]["schemas"]
    assert "FeedbackRecord" in contract["components"]["schemas"]
    assert "GrowthCapabilities" in contract["components"]["schemas"]
    assert "PublicSourceRecord" in contract["components"]["schemas"]
    assert "LearningTaskRecord" in contract["components"]["schemas"]
    assert "SkillRecord" in contract["components"]["schemas"]
    assert "SkillPreviewRequest" in contract["components"]["schemas"]
    assert "SkillPreviewResponse" in contract["components"]["schemas"]
    assert "AdminOverview" in contract["components"]["schemas"]
    assert contract["components"]["schemas"]["ServerPolicy"]["properties"]["full_context_access_enabled"]["type"] == "boolean"
    assert "AutonomyProfile" in contract["components"]["schemas"]
    assert "AutonomyProfileLimits" in contract["components"]["schemas"]
    assert "AutonomyProfileSnapshot" in contract["components"]["schemas"]
    assert "AutonomyProfileUpdate" in contract["components"]["schemas"]
    assert "ManagementSnapshot" in contract["components"]["schemas"]
    assert "autonomy_worker_last_error_code" in contract["components"]["schemas"]["ManagementSnapshot"]["properties"]
    assert "autonomy_worker_consecutive_failures" in contract["components"]["schemas"]["ManagementSnapshot"]["properties"]
    assert "autonomy_worker_last_success_at" in contract["components"]["schemas"]["ManagementSnapshot"]["properties"]
    assert "autonomy_worker_total_ticks" in contract["components"]["schemas"]["ManagementSnapshot"]["properties"]
    assert "autonomy_worker_tick_in_progress" in contract["components"]["schemas"]["ManagementSnapshot"]["properties"]
    assert "ResearchEndpointCheck" in contract["components"]["schemas"]
    assert "ResearchReadinessReport" in contract["components"]["schemas"]
    assert "AuditList" in contract["components"]["schemas"]
    assert "PersonalDataExport" in contract["components"]["schemas"]
    assert "LifeReviewRequest" in contract["components"]["schemas"]
    assert "LifeReviewResponse" in contract["components"]["schemas"]
    assert "LifeReviewOverview" in contract["components"]["schemas"]
    assert "LifeReviewOverviewMetric" in contract["components"]["schemas"]
    assert "LifeReviewIntentionProgress" in contract["components"]["schemas"]
    assert "LifeReviewIntentionPeriod" in contract["components"]["schemas"]
    assert "LifeReviewIntentionPeriodComparison" in contract["components"]["schemas"]
    assert "LifeReviewDailyRecordPeriod" in contract["components"]["schemas"]
    assert "LifeReviewDailyRecordComparison" in contract["components"]["schemas"]
    assert "intention_progress" in contract["components"]["schemas"]["LifeReviewOverview"]["properties"]
    assert "daily_record_comparison" in contract["components"]["schemas"]["LifeReviewOverview"]["properties"]
    assert "LifeRecordRecord" in contract["components"]["schemas"]
    assert "LifeRecordListResponse" in contract["components"]["schemas"]
    assert "LifeRecordDeleteResponse" in contract["components"]["schemas"]
    cognition_capabilities = contract["paths"]["/v1/cognition"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["properties"]["capabilities"]
    assert "source_discovery_enabled" in cognition_capabilities["required"]
    research_body = contract["paths"]["/v1/cognition/research"]["post"]["requestBody"]["content"]["application/json"]["schema"]
    assert research_body["properties"]["source_mode"]["enum"] == ["provided_urls", "discover"]
    assert len(research_body["oneOf"]) == 2
    review_sources = contract["components"]["schemas"]["LifeReviewRequest"]["properties"]["sources"]
    assert review_sources["maxItems"] == 5
    assert "status_history" in review_sources["items"]["enum"]
    assert "user_records" in review_sources["items"]["enum"]
    life_record_create = contract["components"]["schemas"]["LifeRecordCreateRequest"]
    assert life_record_create["properties"]["conversation_use_enabled"]["default"] is False
    life_record_record = contract["components"]["schemas"]["LifeRecordRecord"]
    assert "conversation_use_enabled" in life_record_record["required"]
    assert any(
        parameter["name"] == "X-CSRF-Token"
        for parameter in contract["paths"]["/v1/deletions/confirm"]["post"]["parameters"]
    )
    for path, method in (
        ("/v1/intentions", "post"),
        ("/v1/admin/autonomy-profile", "put"),
        ("/v1/intentions/{id}", "put"),
        ("/v1/intentions/{id}/transition", "post"),
        ("/v1/life-review", "post"),
        ("/v1/life-records", "post"),
        ("/v1/life-records/{record_id}", "put"),
        ("/v1/life-records/{record_id}", "delete"),
        ("/v1/feedback", "post"),
        ("/v1/cognition/research", "post"),
        ("/v1/cognition/research/{research_id}/cancel", "post"),
        ("/v1/sources/read", "post"),
        ("/v1/sources/{source_id}", "delete"),
        ("/v1/learning/tasks", "post"),
        ("/v1/learning/tasks/{task_id}/start", "post"),
        ("/v1/learning/tasks/{task_id}/pause", "post"),
        ("/v1/learning/tasks/{task_id}/resume", "post"),
        ("/v1/learning/tasks/{task_id}/attempts", "post"),
        ("/v1/skills", "post"),
        ("/v1/skills/{skill_id}/{version}/preview", "post"),
        ("/v1/skills/{skill_id}/{version}/evaluate", "post"),
        ("/v1/skills/{skill_id}/{version}/approve", "post"),
        ("/v1/skills/{skill_id}/{version}/activate", "post"),
        ("/v1/skills/{skill_id}/rollback", "post"),
        ("/v1/skills/{skill_id}/{version}/execute", "post"),
    ):
        assert any(
            parameter["name"] == "X-CSRF-Token" and parameter["required"]
            for parameter in contract["paths"][path][method]["parameters"]
        )
