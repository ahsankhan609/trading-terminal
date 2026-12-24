-- What a model says about each item: whether it moves whole markets, and when it was asked.
-- Its sentiment is in news.sentiment, and for each instrument in news_instruments.sentiment.
ALTER TABLE news ADD COLUMN impact real CHECK (impact BETWEEN 0 AND 1);
ALTER TABLE news ADD COLUMN rated_at timestamptz;
CREATE INDEX news_unrated_idx ON news (published_at DESC) WHERE rated_at IS NULL;

-- When Windows showed it as urgent, so that it is shown only once.
ALTER TABLE news ADD COLUMN alerted_at timestamptz;
