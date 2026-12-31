-- The rest of a trade is not closed at 1.5R any more: from there its stop follows the price until the
-- session ends. "win" now means that 1.5R was reached.
ALTER TABLE signals
    ADD ran_at timestamptz,        -- when 1.5R was reached in the session, and the stop began to follow
    ADD trail  double precision;   -- the stop of the rest since then

-- A third strategy, "orb-london": the breakout in the London session on six markets, with any number
-- of entries. signals.day is the day in London.
INSERT INTO paper_accounts (name, notes, currency, start_balance, strategies, markets, risk,
    most_risk, commission, commission_buy, commission_sell, slippage, nights)
VALUES ('London', 'The breakout in the London session on six markets. On older prices it lost a little'
    ' after costs. New prices will show.', 'USD', 100000, '{orb-london}',
    '{US100,US500,GOLD,SILVER,WTI,BRENT}', 0.0025, 0.05, 'order', 1, 1, 0, true)
ON CONFLICT (name) DO NOTHING;

-- Older signals and trades are worked out again from the stored candles, as in 0040.
DELETE FROM paper_trades;
UPDATE signals SET checked = at, moved_at = NULL, half = NULL, closed_at = NULL, exit = NULL,
    result = NULL, r = NULL;
