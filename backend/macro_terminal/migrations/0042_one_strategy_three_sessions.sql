-- ORB is one strategy that is traded in three sessions. Until now each session was stored as a
-- strategy of its own.
ALTER TABLE signals RENAME strategy TO session;
UPDATE signals SET session = CASE session WHEN 'orb' THEN 'new-york' ELSE substr(session, 5) END;
ALTER TABLE signals ADD CONSTRAINT signals_session_check
    CHECK (session IN ('asia', 'london', 'new-york'));
ALTER TABLE paper_accounts RENAME strategies TO sessions;
UPDATE paper_accounts SET sessions = ARRAY(
    SELECT CASE s WHEN 'orb' THEN 'new-york' ELSE substr(s, 5) END FROM unnest(sessions) AS s);

-- The stop that follows the price now ends a trade only when a candle closes beyond it, so all
-- signals are worked out again from the stored candles. The three first accounts mixed old and new
-- rules. Two new ones begin: six markets in all sessions, and the American shares.
DELETE FROM paper_accounts WHERE name IN ('playground', 'Gold Asia', 'London');
DELETE FROM paper_trades;
UPDATE signals SET checked = at, moved_at = NULL, half = NULL, closed_at = NULL, exit = NULL,
    result = NULL, r = NULL, ran_at = NULL, trail = NULL;

INSERT INTO paper_accounts (name, notes, currency, start_balance, sessions, markets, risk,
    most_risk, commission, commission_buy, commission_sell, slippage, nights)
SELECT name, notes, 'USD', 100000, sessions, markets, 0.0025, 0.05, 'order', 1, 1, 0, true
FROM (VALUES
    (1, 'Six markets', 'ORB in all three sessions: gold in Asia, and US100, US500, gold, silver, WTI'
        ' and Brent in London and New York. When London and New York give the same trade, both are'
        ' taken.', '{asia,london,new-york}'::text[], '{US100,US500,GOLD,SILVER,WTI,BRENT}'::text[]),
    (2, 'Shares', 'ORB on the 35 American shares, in the New York session.', '{new-york}'::text[],
        ARRAY(SELECT symbol FROM trade_markets WHERE kind = 'share' ORDER BY id))
) AS new (n, name, notes, sessions, markets)
ORDER BY n
ON CONFLICT (name) DO NOTHING;
