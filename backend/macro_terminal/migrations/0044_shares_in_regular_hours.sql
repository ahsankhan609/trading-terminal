-- Shares are only followed while the American share market is open, 09:30 to 16:00 in New York. The
-- quotes of the night have a spread that is often 50 times wider, and ended trades at prices that no
-- exchange had. No short trading day was stored yet.
DELETE FROM trade_candles c USING trade_markets m
WHERE m.id = c.market_id AND m.kind = 'share'
    AND NOT (c.ts AT TIME ZONE 'America/New_York')::time BETWEEN '09:30' AND '15:59:59';

-- The signals of shares are worked out again from their stored candles, as in 0040, and the accounts
-- that traded shares trade again in order. Accounts without shares keep their trades.
DELETE FROM paper_trades WHERE account_id IN (
    SELECT t.account_id FROM paper_trades t
    JOIN signals s ON s.id = t.signal_id JOIN trade_markets m ON m.id = s.market_id
    WHERE m.kind = 'share');
UPDATE signals s SET checked = at, moved_at = NULL, half = NULL, closed_at = NULL, exit = NULL,
    result = NULL, r = NULL, ran_at = NULL, trail = NULL
FROM trade_markets m WHERE m.id = s.market_id AND m.kind = 'share';
