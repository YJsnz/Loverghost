ALTER TABLE thought_pool ADD COLUMN source_research_id TEXT
    REFERENCES cognitive_research(id) ON DELETE CASCADE;
ALTER TABLE thought_pool ADD COLUMN evidence_ids_json TEXT NOT NULL DEFAULT '[]'
    CHECK(json_valid(evidence_ids_json));

CREATE INDEX thoughts_research_source ON thought_pool(source_research_id)
    WHERE source_research_id IS NOT NULL;
