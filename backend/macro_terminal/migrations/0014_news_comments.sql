-- What a model writes about an item, kept so that it is asked only once.
-- The ratings are beside it: news.sentiment, and news_instruments.sentiment for each instrument.
ALTER TABLE news ADD COLUMN comment text;
ALTER TABLE news ADD COLUMN comment_model text;
ALTER TABLE news ADD COLUMN commented_at timestamptz;
ALTER TABLE news_instruments ADD COLUMN comment text;
CREATE INDEX news_uncommented_idx ON news (published_at DESC)
    WHERE rated_at IS NOT NULL AND commented_at IS NULL;
