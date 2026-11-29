ALTER TABLE cognitive_research
ADD COLUMN source_mode TEXT NOT NULL DEFAULT 'provided_urls'
CHECK(source_mode IN ('provided_urls','discover'));
