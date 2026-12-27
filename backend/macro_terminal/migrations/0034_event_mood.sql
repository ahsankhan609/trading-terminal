-- How good or bad the event in the headline is, from FinBERT on this laptop (finbert.py). What the
-- news means for each price is in news_instruments.sentiment.
ALTER TABLE news ADD COLUMN event_mood real CHECK (event_mood BETWEEN -1 AND 1);
