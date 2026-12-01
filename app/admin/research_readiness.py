from __future__ import annotations

import os
import socket
import ssl
from collections.abc import Callable
from typing import Literal

from app.admin.schemas import ResearchEndpointCheck, ResearchReadinessReport
from app.autonomy.preferences import AutonomyProfileSnapshot
from app.growth.web_read import (
    PublicReadError,
    _PinnedHTTPSConnection,
    _public_ip,
    _resolve_addresses,
)
from app.settings import Settings


MODEL_HOST = "api.deepseek.com"
SEARCH_HOST = "api.search.brave.com"
SOURCE_HOST = "example.org"
EndpointState = Literal["not_checked", "disabled", "missing_key", "mock", "connected", "blocked"]


def probe_public_https(
    host: str,
    *,
    timeout_seconds: float = 3.0,
    resolver: Callable[[str], list[str]] | None = None,
    connection_factory: Callable[[str, str, float], object] | None = None,
) -> ResearchEndpointCheck:
    """Check pinned public DNS and TLS only; send no HTTP request or payload."""
    resolve = resolver or _resolve_addresses
    create_connection = connection_factory or _PinnedHTTPSConnection
    try:
        addresses = resolve(host)
    except PublicReadError as exc:
        return ResearchEndpointCheck(state="blocked", error_code=exc.code)
    except (OSError, socket.gaierror):
        return ResearchEndpointCheck(state="blocked", error_code="dns_resolution_failed")
    except Exception:
        return ResearchEndpointCheck(state="blocked", error_code="network_probe_failed")

    if not addresses or any(not _public_ip(address) for address in addresses):
        return ResearchEndpointCheck(state="blocked", error_code="non_public_address")

    connection = None
    try:
        connection = create_connection(host, addresses[0], timeout_seconds)
        connection.connect()
        return ResearchEndpointCheck(state="connected")
    except (TimeoutError, socket.timeout):
        return ResearchEndpointCheck(state="blocked", error_code="network_timeout")
    except ssl.SSLError:
        return ResearchEndpointCheck(state="blocked", error_code="tls_handshake_failed")
    except OSError:
        return ResearchEndpointCheck(state="blocked", error_code="network_unavailable")
    except Exception:
        return ResearchEndpointCheck(state="blocked", error_code="network_probe_failed")
    finally:
        if connection is not None:
            try:
                connection.close()
            except OSError:
                pass


def build_research_readiness(
    *,
    settings: Settings,
    personal_profile: AutonomyProfileSnapshot,
    restore_quarantined: bool,
    probe: Callable[[str], ResearchEndpointCheck] | None = None,
) -> ResearchReadinessReport:
    probe = probe or probe_public_https
    model_key_configured = bool(os.environ.get("DEEPSEEK_API_KEY", "").strip())
    search_key_configured = bool(os.environ.get("BRAVE_SEARCH_API_KEY", "").strip())

    personal = personal_profile.effective
    server_research_allowed = "cognitive_research" in settings.autonomy.allowed_categories
    personal_research_allowed = "cognitive_research" in personal.allowed_categories
    research_quota_available = personal.max_research_tasks_daily > 0
    model_budget_available = (
        min(settings.budget.daily_micro, personal.daily_model_budget_micro or 0) > 0
        and settings.budget.background_fraction > 0
    )
    research_gate_open = all(
        (
            not restore_quarantined,
            settings.autonomy.enabled,
            server_research_allowed,
            personal.autonomy_enabled,
            personal_research_allowed,
            research_quota_available,
            settings.learning.enabled,
            model_budget_available,
        )
    )

    if settings.model.provider == "mock":
        model_endpoint = ResearchEndpointCheck(state="mock")
    elif not research_gate_open:
        model_endpoint = ResearchEndpointCheck(state="disabled")
    elif not model_key_configured:
        model_endpoint = ResearchEndpointCheck(state="missing_key")
    else:
        model_endpoint = probe(MODEL_HOST)

    source_endpoint = (
        probe(SOURCE_HOST)
        if research_gate_open and settings.web_read.enabled
        else ResearchEndpointCheck(state="disabled")
    )
    if not settings.web_search.enabled:
        search_endpoint = ResearchEndpointCheck(state="disabled")
    elif not research_gate_open:
        search_endpoint = ResearchEndpointCheck(state="disabled")
    elif not search_key_configured:
        search_endpoint = ResearchEndpointCheck(state="missing_key")
    else:
        search_endpoint = probe(SEARCH_HOST)

    live_background_research_ready = all(
        (
            research_gate_open,
            settings.web_read.enabled,
            settings.model.provider == "deepseek",
            model_key_configured,
            model_endpoint.state == "connected",
            source_endpoint.state == "connected",
            model_budget_available,
        )
    )
    autonomous_source_discovery_ready = all(
        (
            live_background_research_ready,
            settings.web_search.enabled,
            search_key_configured,
            search_endpoint.state == "connected",
        )
    )

    return ResearchReadinessReport(
        server_autonomy_enabled=settings.autonomy.enabled and not restore_quarantined,
        server_research_allowed=server_research_allowed,
        personal_autonomy_enabled=personal.autonomy_enabled and not restore_quarantined,
        personal_research_allowed=personal_research_allowed,
        research_quota_available=research_quota_available,
        learning_enabled=settings.learning.enabled,
        web_read_enabled=settings.web_read.enabled,
        web_search_enabled=settings.web_search.enabled,
        model_provider=settings.model.provider,
        model_id=settings.model.model_id or "mock-v1",
        model_key_configured=model_key_configured,
        model_endpoint=model_endpoint,
        source_endpoint=source_endpoint,
        search_key_configured=search_key_configured,
        search_endpoint=search_endpoint,
        model_budget_available=model_budget_available,
        live_background_research_ready=live_background_research_ready,
        autonomous_source_discovery_ready=autonomous_source_discovery_ready,
    )
