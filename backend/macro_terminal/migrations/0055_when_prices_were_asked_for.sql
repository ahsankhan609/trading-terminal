-- When the source last gave its newest candles. Without a new one, its market did not trade until then.
ALTER TABLE history ADD COLUMN asked_at timestamptz;
