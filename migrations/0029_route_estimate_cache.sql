CREATE TABLE route_estimate_cache (
    route_hash TEXT PRIMARY KEY CHECK(length(route_hash)=64),
    mode TEXT NOT NULL CHECK(mode IN ('driving','transit')),
    duration_seconds INTEGER NOT NULL CHECK(duration_seconds BETWEEN 1 AND 2592000),
    distance_meters INTEGER CHECK(distance_meters IS NULL OR distance_meters BETWEEN 0 AND 10000000),
    provider TEXT NOT NULL CHECK(provider='amap_v5'),
    queried_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    CHECK(expires_at>queried_at)
);

CREATE INDEX route_estimate_cache_expiry_idx ON route_estimate_cache(expires_at);

CREATE TABLE route_request_ledger (
    id TEXT PRIMARY KEY,
    route_hash TEXT NOT NULL CHECK(length(route_hash)=64),
    mode TEXT NOT NULL CHECK(mode IN ('driving','transit')),
    status TEXT NOT NULL CHECK(status IN ('pending','success','failed')),
    error_code TEXT,
    attempted_at TEXT NOT NULL,
    CHECK(error_code IS NULL OR error_code GLOB '[a-z]*')
);

CREATE INDEX route_request_ledger_attempted_idx ON route_request_ledger(attempted_at,status);
