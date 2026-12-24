-- Names that the user added, by which news about an instrument is also found.
ALTER TABLE instruments ADD COLUMN news_names text[] NOT NULL DEFAULT '{}';
-- The rules know more names now, so the stored news is searched again.
UPDATE instruments SET news_tagged_at = NULL;
