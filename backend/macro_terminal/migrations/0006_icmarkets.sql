-- Prices can come from a second broker, IC Markets, in its own copy of MetaTrader 5.
ALTER TABLE instruments
    DROP CONSTRAINT instruments_asset_class_check,
    ADD CONSTRAINT instruments_asset_class_check CHECK (
        asset_class IN
            ('metal', 'energy', 'index', 'fx', 'rate', 'stock', 'fund', 'crypto', 'other')
    ),
    -- mt5 is MetaQuotes-Demo. It keeps that name because the stored candles have it.
    ADD COLUMN feed text NOT NULL DEFAULT 'yahoo' CHECK (feed IN ('mt5', 'icmarkets', 'yahoo')),
    DROP CONSTRAINT instruments_capital_epic_key,
    ADD UNIQUE (feed, broker_symbol),
    -- Two brokers' candles are never mixed in one series. Until they have been compared, the new
    -- broker's version of an instrument is a row of its own, which only loads history.
    ADD COLUMN candidate_for smallint UNIQUE REFERENCES instruments (id);

UPDATE instruments SET feed = 'mt5' WHERE broker_symbol IS NOT NULL;

INSERT INTO instruments (symbol, name, asset_class, is_reference, price_decimals, broker_symbol,
    sort_order, in_watchlist, feed, candidate_for)
SELECT symbol || '.IC', name, asset_class, is_reference, price_decimals, broker_symbol,
    sort_order, false, 'icmarkets', id
FROM instruments WHERE feed = 'mt5' ORDER BY id;

-- Oil is live at IC Markets, but only since March 2023. What Yahoo gave stays, out of sight.
CREATE TEMPORARY TABLE oil ON COMMIT DROP AS
SELECT * FROM instruments WHERE symbol IN ('BRENT', 'WTI');

UPDATE instruments SET symbol = symbol || '.YAHOO', name = name || ' (futures, Yahoo Finance)',
    aliases = '{}', in_watchlist = false
WHERE id IN (SELECT id FROM oil);

INSERT INTO instruments (symbol, name, asset_class, price_decimals, broker_symbol, aliases,
    sort_order, in_watchlist, feed)
SELECT symbol, name, asset_class, 3, CASE symbol WHEN 'BRENT' THEN 'XBRUSD' ELSE 'XTIUSD' END,
    aliases, sort_order, in_watchlist, 'icmarkets'
FROM oil ORDER BY sort_order;

-- IC Markets' clock is always 7 hours ahead of New York: UTC+2, and UTC+3 on the American summer
-- dates. The buckets now start at 17:00 in New York instead of following the European dates, so that
-- they line up with its 4h and daily candles. (Months are right for both brokers.)
-- The jobs that fill the old views must not run while the views are replaced.
SELECT _timescaledb_functions.stop_background_workers();

DROP MATERIALIZED VIEW candles_2h;
DROP MATERIALIZED VIEW candles_6h;
DROP MATERIALIZED VIEW candles_12h;
DROP MATERIALIZED VIEW candles_1mo;

CREATE MATERIALIZED VIEW candles_2h
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT instrument_id,
    time_bucket('2 hours', ts, 'America/New_York', "offset" => INTERVAL '1 hour') AS ts,
    first(bid_open, ts) AS bid_open, max(bid_high) AS bid_high, min(bid_low) AS bid_low,
    last(bid_close, ts) AS bid_close, sum(volume) AS volume, avg(spread) AS spread
FROM candles WHERE timeframe = '1m' GROUP BY 1, 2 WITH NO DATA;

CREATE MATERIALIZED VIEW candles_6h
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT instrument_id,
    time_bucket('6 hours', ts, 'America/New_York', "offset" => INTERVAL '-7 hours') AS ts,
    first(bid_open, ts) AS bid_open, max(bid_high) AS bid_high, min(bid_low) AS bid_low,
    last(bid_close, ts) AS bid_close, sum(volume) AS volume, avg(spread) AS spread
FROM candles WHERE timeframe = '1m' GROUP BY 1, 2 WITH NO DATA;

CREATE MATERIALIZED VIEW candles_12h
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT instrument_id,
    time_bucket('12 hours', ts, 'America/New_York', "offset" => INTERVAL '-7 hours') AS ts,
    first(bid_open, ts) AS bid_open, max(bid_high) AS bid_high, min(bid_low) AS bid_low,
    last(bid_close, ts) AS bid_close, sum(volume) AS volume, avg(spread) AS spread
FROM candles WHERE timeframe = '1m' GROUP BY 1, 2 WITH NO DATA;

CREATE MATERIALIZED VIEW candles_1mo
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT instrument_id,
    time_bucket('1 month', ts, 'America/New_York', "offset" => INTERVAL '-7 hours') AS ts,
    first(bid_open, ts) AS bid_open, max(bid_high) AS bid_high, min(bid_low) AS bid_low,
    last(bid_close, ts) AS bid_close, sum(volume) AS volume, avg(spread) AS spread
FROM candles WHERE timeframe = '1d' GROUP BY 1, 2 WITH NO DATA;

SELECT add_continuous_aggregate_policy('candles_2h', NULL, INTERVAL '1 day',
    schedule_interval => INTERVAL '30 minutes', buckets_per_batch => 0);
SELECT add_continuous_aggregate_policy('candles_6h', NULL, INTERVAL '1 day',
    schedule_interval => INTERVAL '30 minutes', buckets_per_batch => 0);
SELECT add_continuous_aggregate_policy('candles_12h', NULL, INTERVAL '2 days',
    schedule_interval => INTERVAL '30 minutes', buckets_per_batch => 0);
SELECT add_continuous_aggregate_policy('candles_1mo', NULL, INTERVAL '2 months',
    schedule_interval => INTERVAL '30 minutes', buckets_per_batch => 0);

SELECT _timescaledb_functions.start_background_workers();
