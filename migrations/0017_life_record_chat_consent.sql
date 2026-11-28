ALTER TABLE life_records
ADD COLUMN conversation_use_enabled INTEGER NOT NULL DEFAULT 0
CHECK(conversation_use_enabled IN (0,1));
