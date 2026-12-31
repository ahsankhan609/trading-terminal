-- The first candle of a share at IC Markets can begin with an old quote from before the opening, which
-- made boxes too high and ended trades. The opening of each day comes from the exchange instead. The
-- two sources stay apart: this is only for the rules of ORB.
CREATE TABLE trade_openings (
    market_id smallint NOT NULL REFERENCES trade_markets (id) ON DELETE CASCADE,
    day date NOT NULL,             -- in New York
    open double precision,         -- the candle at 09:30. NULL: nothing was traded in it
    high double precision,
    low double precision,
    close double precision,
    box_high double precision,     -- 09:30 to 10:00. NULL: the exchange gave none, so IC Markets counts
    box_low double precision,
    PRIMARY KEY (market_id, day)
);

-- The candles that the rules use. "known" is false for a share until the opening of its day is there.
CREATE VIEW trade_bars AS
SELECT c.market_id, c.ts,
    CASE WHEN o.replaces THEN o.open ELSE c.open END AS open,
    CASE WHEN o.replaces THEN o.high ELSE c.high END AS high,
    CASE WHEN o.replaces THEN o.low ELSE c.low END AS low,
    CASE WHEN o.replaces THEN o.close ELSE c.close END AS close,
    CASE WHEN o.replaces THEN NULL ELSE c.spread END AS spread,
    m.kind <> 'share' OR o.market_id IS NOT NULL AS known
FROM trade_candles c
JOIN trade_markets m ON m.id = c.market_id
LEFT JOIN LATERAL (
    SELECT t.*, t.box_high IS NOT NULL AND (c.ts AT TIME ZONE 'America/New_York')::time = '09:30' AS replaces
    FROM trade_openings t
    WHERE m.kind = 'share' AND t.market_id = c.market_id
        AND t.day = (c.ts AT TIME ZONE 'America/New_York')::date
) o ON true
WHERE NOT coalesce(o.replaces, false) OR o.open IS NOT NULL;
