-- News that must not be missed, and what was opened already.
ALTER TABLE news ADD COLUMN urgent boolean NOT NULL DEFAULT false;
ALTER TABLE news ADD COLUMN read_at timestamptz;

-- When the stored news was searched for this instrument. Empty for one that was just added.
ALTER TABLE instruments ADD COLUMN news_tagged_at timestamptz;
