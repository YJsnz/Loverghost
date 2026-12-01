from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import ValidationError

from app.life_planning.routes import (
    AMapRouteProvider,
    CommuteError,
    RouteHTTPResponse,
    RouteRequest,
)
from app.settings import load_settings
from app.storage.db import migrate, open_database


NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
DRIVING_RESPONSE = {
    "status": "1",
    "info": "OK",
    "infocode": "10000",
    "route": {"paths": [{"distance": "12500", "cost": {"duration": "1800"}}]},
}
TRANSIT_RESPONSE = {
    "status": "1",
    "info": "OK",
    "infocode": "10000",
    "route": {"transits": [{"distance": "17200", "cost": {"duration": "2760"}}]},
}


class FakeTransport:
    def __init__(self, bodies: list[RouteHTTPResponse] | None = None) -> None:
        self.bodies = bodies or [
            RouteHTTPResponse(200, json.dumps(DRIVING_RESPONSE).encode("utf-8"))
        ]
        self.calls: list[tuple[object, float, int]] = []

    def __call__(self, request, timeout, max_bytes):
        self.calls.append((request, timeout, max_bytes))
        index = min(len(self.calls) - 1, len(self.bodies) - 1)
        return self.bodies[index]


def _request(**updates) -> RouteRequest:
    values = {
        "mode": "driving",
        "origin": "114.1001,22.5002",
        "destination": "114.2003,22.6004",
        "city1": None,
        "city2": None,
        "departure_at": None,
    }
    values.update(updates)
    return RouteRequest.model_validate(values)


def _connection(path):
    connection = open_database(path)
    migrate(connection)
    return connection


def test_route_request_validates_coordinate_bounds_city_codes_and_timezone() -> None:
    with pytest.raises(ValidationError):
        _request(origin="181,22")
    with pytest.raises(ValidationError):
        _request(destination="114.1234567,22.1")
    with pytest.raises(ValidationError):
        _request(mode="transit")
    with pytest.raises(ValidationError):
        _request(mode="transit", city1="010", city2="010", departure_at="2026-12-02T09:54:00")
    with pytest.raises(ValidationError):
        _request(mode="driving", city1="010")


def test_disabled_or_unapproved_route_lookup_never_calls_transport(tmp_path) -> None:
    connection = _connection(tmp_path / "disabled-route.db")
    transport = FakeTransport()
    provider = AMapRouteProvider(api_key="synthetic-key", enabled=False, transport=transport)
    try:
        with pytest.raises(CommuteError, match="commute_disabled"):
            provider.estimate(connection, _request(), now=NOW, user_authorized=True)
        provider.enabled = True
        with pytest.raises(CommuteError, match="location_consent_required"):
            provider.estimate(connection, _request(), now=NOW, user_authorized=False)
        with pytest.raises(CommuteError, match="amap_key_missing"):
            AMapRouteProvider(api_key=None, enabled=True, transport=transport).estimate(
                connection, _request(), now=NOW, user_authorized=True
            )
        assert transport.calls == []
    finally:
        connection.close()


def test_route_lookup_rejects_caller_transaction_before_network_io(tmp_path) -> None:
    connection = _connection(tmp_path / "route-active-transaction.db")
    transport = FakeTransport()
    provider = AMapRouteProvider(api_key="synthetic-key", enabled=True, transport=transport)
    try:
        connection.execute("BEGIN IMMEDIATE")
        with pytest.raises(CommuteError, match="route_transaction_active"):
            provider.estimate(connection, _request(), now=NOW, user_authorized=True)
        assert transport.calls == []
        connection.rollback()
    finally:
        connection.close()


def test_driving_route_is_parsed_and_coordinate_cache_stores_no_raw_location(tmp_path) -> None:
    connection = _connection(tmp_path / "driving-route.db")
    transport = FakeTransport()
    provider = AMapRouteProvider(
        api_key="synthetic-key", enabled=True, cache_ttl_seconds=900, transport=transport
    )
    try:
        route_request = _request()
        estimate = provider.estimate(
            connection, route_request, now=NOW, user_authorized=True
        )
        assert estimate.provider == "amap_v5"
        assert estimate.mode == "driving"
        assert estimate.duration_seconds == 1800
        assert estimate.distance_meters == 12500
        assert estimate.cache_hit is False
        http_request, timeout, max_bytes = transport.calls[0]
        assert urlsplit(http_request.full_url).path == "/v5/direction/driving"
        parameters = parse_qs(urlsplit(http_request.full_url).query)
        assert parameters["show_fields"] == ["cost"]
        assert parameters["origin"] == [route_request.origin]
        assert parameters["destination"] == [route_request.destination]
        assert parameters["key"] == ["synthetic-key"]
        assert timeout == 8 and max_bytes == 131_072

        cached = provider.estimate(
            connection,
            route_request,
            now=NOW + timedelta(minutes=5),
            user_authorized=True,
        )
        assert cached.cache_hit is True
        assert cached.queried_at == estimate.queried_at
        assert len(transport.calls) == 1
        assert connection.execute("SELECT COUNT(*) FROM route_estimate_cache").fetchone()[0] == 1
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(route_estimate_cache)")
        }
        assert "origin" not in columns and "destination" not in columns
        stored = json.dumps(dict(connection.execute("SELECT * FROM route_estimate_cache").fetchone()))
        assert route_request.origin not in stored
        assert route_request.destination not in stored

        refreshed = provider.estimate(
            connection,
            route_request,
            now=NOW + timedelta(minutes=16),
            user_authorized=True,
        )
        assert refreshed.cache_hit is False
        assert len(transport.calls) == 2
    finally:
        connection.close()


def test_transit_route_uses_authorized_city_and_departure_time(tmp_path) -> None:
    connection = _connection(tmp_path / "transit-route.db")
    transport = FakeTransport(
        [RouteHTTPResponse(200, json.dumps(TRANSIT_RESPONSE).encode("utf-8"))]
    )
    provider = AMapRouteProvider(api_key="synthetic-key", enabled=True, transport=transport)
    try:
        route_request = _request(
            mode="transit",
            city1="0755",
            city2="0755",
            departure_at="2026-12-02T09:54:00+08:00",
        )
        estimate = provider.estimate(
            connection, route_request, now=NOW, user_authorized=True
        )
        parameters = parse_qs(urlsplit(transport.calls[0][0].full_url).query)
        assert urlsplit(transport.calls[0][0].full_url).path == "/v5/direction/transit/integrated"
        assert parameters["city1"] == ["0755"]
        assert parameters["city2"] == ["0755"]
        assert parameters["date"] == ["2026-12-02"]
        assert parameters["time"] == ["9-54"]
        assert estimate.duration_seconds == 2760
        assert estimate.distance_meters == 17200
    finally:
        connection.close()


def test_route_query_limits_count_uncached_attempts_and_allow_cache_hits(tmp_path) -> None:
    connection = _connection(tmp_path / "route-budget.db")
    transport = FakeTransport()
    provider = AMapRouteProvider(
        api_key="synthetic-key",
        enabled=True,
        max_queries_daily=1,
        max_queries_monthly=2,
        transport=transport,
    )
    try:
        route_request = _request()
        assert provider.estimate(
            connection, route_request, now=NOW, user_authorized=True
        ).cache_hit is False
        assert provider.estimate(
            connection,
            route_request,
            now=NOW + timedelta(minutes=1),
            user_authorized=True,
        ).cache_hit is True
        with pytest.raises(CommuteError, match="daily_route_limit"):
            provider.estimate(
                connection,
                _request(destination="114.2004,22.6004"),
                now=NOW + timedelta(minutes=2),
                user_authorized=True,
            )
        assert len(transport.calls) == 1
        assert connection.execute(
            "SELECT COUNT(*) FROM route_request_ledger"
        ).fetchone()[0] == 1
    finally:
        connection.close()


def test_failed_provider_attempt_is_reserved_against_query_budget(tmp_path) -> None:
    connection = _connection(tmp_path / "route-failed-budget.db")
    transport = FakeTransport([RouteHTTPResponse(503, b"private provider error")])
    provider = AMapRouteProvider(
        api_key="synthetic-key",
        enabled=True,
        max_queries_daily=1,
        transport=transport,
    )
    try:
        with pytest.raises(CommuteError, match="route_http_error"):
            provider.estimate(connection, _request(), now=NOW, user_authorized=True)
        with pytest.raises(CommuteError, match="daily_route_limit"):
            provider.estimate(
                connection,
                _request(destination="114.2004,22.6004"),
                now=NOW + timedelta(minutes=1),
                user_authorized=True,
            )
        ledger = connection.execute(
            "SELECT status,error_code,route_hash FROM route_request_ledger"
        ).fetchone()
        assert ledger["status"] == "failed"
        assert ledger["error_code"] == "route_http_error"
        assert _request().origin not in str(dict(ledger))
        assert len(transport.calls) == 1
    finally:
        connection.close()


@pytest.mark.parametrize(
    ("response", "error_code"),
    [
        ({"status": "0", "info": "key or coordinate leaked", "infocode": "10001"}, "route_provider_rejected"),
        ({"status": "1", "infocode": "10000", "route": {"paths": [{"cost": {}}]}}, "route_duration_invalid"),
        ({"status": "1", "infocode": "10000", "route": {"paths": []}}, "route_not_found"),
    ],
)
def test_invalid_provider_data_is_sanitized_and_not_cached(tmp_path, response, error_code) -> None:
    connection = _connection(tmp_path / f"route-error-{error_code}.db")
    transport = FakeTransport([RouteHTTPResponse(200, json.dumps(response).encode("utf-8"))])
    provider = AMapRouteProvider(api_key="synthetic-key", enabled=True, transport=transport)
    try:
        with pytest.raises(CommuteError) as error:
            provider.estimate(connection, _request(), now=NOW, user_authorized=True)
        assert error.value.code == error_code
        assert "synthetic-key" not in str(error.value)
        assert "114.1001" not in str(error.value)
        assert connection.execute("SELECT COUNT(*) FROM route_estimate_cache").fetchone()[0] == 0
    finally:
        connection.close()


def test_redirect_http_error_and_oversized_payload_are_rejected(tmp_path) -> None:
    connection = _connection(tmp_path / "route-transport-errors.db")
    try:
        for response, expected in (
            (RouteHTTPResponse(302, b""), "route_redirect_rejected"),
            (RouteHTTPResponse(503, b"secret"), "route_http_error"),
            (RouteHTTPResponse(200, b"x" * 131_073), "route_response_too_large"),
        ):
            provider = AMapRouteProvider(
                api_key="synthetic-key", enabled=True,
                transport=FakeTransport([response]),
            )
            with pytest.raises(CommuteError, match=expected):
                provider.estimate(connection, _request(), now=NOW, user_authorized=True)
        assert connection.execute("SELECT COUNT(*) FROM route_estimate_cache").fetchone()[0] == 0
    finally:
        connection.close()


def test_commute_env_and_factory_are_disabled_by_default(monkeypatch) -> None:
    monkeypatch.delenv("LIFEAGENT_COMMUTE_ENABLED", raising=False)
    monkeypatch.delenv("AMAP_WEB_SERVICE_KEY", raising=False)
    provider = AMapRouteProvider.from_settings(load_settings())
    assert provider.enabled is False
    assert provider._api_key == ""
