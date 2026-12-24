-- Symbols on MetaQuotes-Demo. An instrument without one gets its prices from Yahoo Finance.
UPDATE instruments SET broker_symbol = v.broker_symbol
FROM (VALUES
    ('GOLD', 'XAUUSD'), ('SILVER', 'XAGUSD'), ('US100', 'USTEC'), ('US500', 'US500'),
    ('EURUSD', 'EURUSD'), ('GBPUSD', 'GBPUSD'), ('USDCHF', 'USDCHF'), ('USDJPY', 'USDJPY'),
    ('EURJPY', 'EURJPY'), ('GBPJPY', 'GBPJPY'), ('CHFJPY', 'CHFJPY')
) AS v (symbol, broker_symbol)
WHERE instruments.symbol = v.symbol;

-- Daily history reaches back to 1971. Monthly chunks would make more than 600 of them.
SELECT set_chunk_time_interval('candles', INTERVAL '3 months');

-- How far each series has been loaded, so an interrupted download continues where it stopped.
CREATE TABLE history (
    instrument_id  smallint NOT NULL REFERENCES instruments (id),
    timeframe      text NOT NULL,
    next_before    timestamptz,                    -- the next request asks for candles before this
    complete       boolean NOT NULL DEFAULT false, -- the source has nothing older
    first_candle   timestamptz,
    last_candle    timestamptz,
    candles        bigint,                         -- counted at the last gap check
    checked_at     timestamptz,                    -- last gap check
    PRIMARY KEY (instrument_id, timeframe)
);

-- Missing candles that market closures do not explain.
CREATE TABLE gaps (
    instrument_id  smallint NOT NULL REFERENCES instruments (id),
    timeframe      text NOT NULL,
    starts_at      timestamptz NOT NULL,           -- first missing candle
    ends_at        timestamptz NOT NULL,           -- next candle that exists
    attempts       smallint NOT NULL DEFAULT 0,    -- times the source was asked again
    -- open: not asked again yet. quiet: a short stretch without trades.
    -- missing: a longer stretch that the source does not have.
    status         text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'quiet', 'missing')),
    PRIMARY KEY (instrument_id, timeframe, starts_at, ends_at)
);

-- Timeframes the sources do not supply. Buckets follow the broker's clock (Europe/Helsinki has the
-- same offset and daylight saving), so they line up with the 4h, 1d and 1w candles it sends.
CREATE MATERIALIZED VIEW candles_2m
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT instrument_id, time_bucket('2 minutes', ts) AS ts,
    first(bid_open, ts) AS bid_open, max(bid_high) AS bid_high, min(bid_low) AS bid_low,
    last(bid_close, ts) AS bid_close, sum(volume) AS volume, avg(spread) AS spread
FROM candles WHERE timeframe = '1m' GROUP BY 1, 2 WITH NO DATA;

CREATE MATERIALIZED VIEW candles_3m
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT instrument_id, time_bucket('3 minutes', ts) AS ts,
    first(bid_open, ts) AS bid_open, max(bid_high) AS bid_high, min(bid_low) AS bid_low,
    last(bid_close, ts) AS bid_close, sum(volume) AS volume, avg(spread) AS spread
FROM candles WHERE timeframe = '1m' GROUP BY 1, 2 WITH NO DATA;

CREATE MATERIALIZED VIEW candles_10m
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT instrument_id, time_bucket('10 minutes', ts) AS ts,
    first(bid_open, ts) AS bid_open, max(bid_high) AS bid_high, min(bid_low) AS bid_low,
    last(bid_close, ts) AS bid_close, sum(volume) AS volume, avg(spread) AS spread
FROM candles WHERE timeframe = '1m' GROUP BY 1, 2 WITH NO DATA;

CREATE MATERIALIZED VIEW candles_2h
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT instrument_id, time_bucket('2 hours', ts, 'Europe/Helsinki') AS ts,
    first(bid_open, ts) AS bid_open, max(bid_high) AS bid_high, min(bid_low) AS bid_low,
    last(bid_close, ts) AS bid_close, sum(volume) AS volume, avg(spread) AS spread
FROM candles WHERE timeframe = '1m' GROUP BY 1, 2 WITH NO DATA;

CREATE MATERIALIZED VIEW candles_6h
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT instrument_id, time_bucket('6 hours', ts, 'Europe/Helsinki') AS ts,
    first(bid_open, ts) AS bid_open, max(bid_high) AS bid_high, min(bid_low) AS bid_low,
    last(bid_close, ts) AS bid_close, sum(volume) AS volume, avg(spread) AS spread
FROM candles WHERE timeframe = '1m' GROUP BY 1, 2 WITH NO DATA;

CREATE MATERIALIZED VIEW candles_12h
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT instrument_id, time_bucket('12 hours', ts, 'Europe/Helsinki') AS ts,
    first(bid_open, ts) AS bid_open, max(bid_high) AS bid_high, min(bid_low) AS bid_low,
    last(bid_close, ts) AS bid_close, sum(volume) AS volume, avg(spread) AS spread
FROM candles WHERE timeframe = '1m' GROUP BY 1, 2 WITH NO DATA;

CREATE MATERIALIZED VIEW candles_1mo
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT instrument_id, time_bucket('1 month', ts, 'Europe/Helsinki') AS ts,
    first(bid_open, ts) AS bid_open, max(bid_high) AS bid_high, min(bid_low) AS bid_low,
    last(bid_close, ts) AS bid_close, sum(volume) AS volume, avg(spread) AS spread
FROM candles WHERE timeframe = '1d' GROUP BY 1, 2 WITH NO DATA;

-- Every 30 minutes, recalculate the buckets that changed. The newest buckets are left out:
-- they are calculated from the candles whenever a view is read, so they are never out of date.
-- buckets_per_batch 0 does it in one pass; the default of 10 rows at a time takes many minutes.
SELECT add_continuous_aggregate_policy('candles_2m', NULL, INTERVAL '1 hour',
    schedule_interval => INTERVAL '30 minutes', buckets_per_batch => 0);
SELECT add_continuous_aggregate_policy('candles_3m', NULL, INTERVAL '1 hour',
    schedule_interval => INTERVAL '30 minutes', buckets_per_batch => 0);
SELECT add_continuous_aggregate_policy('candles_10m', NULL, INTERVAL '1 hour',
    schedule_interval => INTERVAL '30 minutes', buckets_per_batch => 0);
SELECT add_continuous_aggregate_policy('candles_2h', NULL, INTERVAL '1 day',
    schedule_interval => INTERVAL '30 minutes', buckets_per_batch => 0);
SELECT add_continuous_aggregate_policy('candles_6h', NULL, INTERVAL '1 day',
    schedule_interval => INTERVAL '30 minutes', buckets_per_batch => 0);
SELECT add_continuous_aggregate_policy('candles_12h', NULL, INTERVAL '2 days',
    schedule_interval => INTERVAL '30 minutes', buckets_per_batch => 0);
SELECT add_continuous_aggregate_policy('candles_1mo', NULL, INTERVAL '2 months',
    schedule_interval => INTERVAL '30 minutes', buckets_per_batch => 0);
