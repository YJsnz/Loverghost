INSERT OR IGNORE INTO dependencies(parent_type,parent_id,child_type,child_id)
SELECT 'event',json_extract(source.value,'$.source_event_id'),'world_event',world_events.id
FROM world_events,json_each(world_events.evidence_json) AS source
WHERE json_extract(source.value,'$.source_event_id') IS NOT NULL;
