CREATE TABLE admin_accounts(
    id TEXT PRIMARY KEY CHECK(id='admin'),
    password_salt BLOB NOT NULL CHECK(length(password_salt)=16),
    password_hash BLOB NOT NULL CHECK(length(password_hash)=32),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE auth_sessions(
    token_hash BLOB PRIMARY KEY CHECK(length(token_hash)=32),
    csrf_hash BLOB NOT NULL CHECK(length(csrf_hash)=32),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL CHECK(expires_at>created_at),
    revoked_at TEXT CHECK(revoked_at IS NULL OR revoked_at>=created_at)
);
CREATE INDEX auth_sessions_expiry ON auth_sessions(expires_at,revoked_at);
