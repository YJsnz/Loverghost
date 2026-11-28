ALTER TABLE deletion_previews ADD COLUMN idempotency_key_hash BLOB;
ALTER TABLE deletion_previews ADD COLUMN result_json TEXT
    CHECK(result_json IS NULL OR json_valid(result_json));
CREATE UNIQUE INDEX deletion_previews_idempotency
    ON deletion_previews(idempotency_key_hash)
    WHERE idempotency_key_hash IS NOT NULL;
