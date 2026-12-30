-- A second strategy, "orb-asia": the same breakout on gold in the Asian session, with any number of
-- entries, and an account that trades nothing else. For it, signals.day is the day in Tokyo and
-- signals.number goes on from 1.

-- One candle gives at most one signal, also when a corrected candle changes the numbers of a day.
CREATE UNIQUE INDEX signals_one_a_candle ON signals (strategy, market_id, at);

INSERT INTO paper_accounts (name, notes, currency, start_balance, strategies, markets, risk,
    most_risk, commission, commission_buy, commission_sell, slippage, nights)
VALUES ('Gold Asia', 'A test of one idea: gold in the Asian session, with a target of 1.5R. It did'
    ' best among many versions on older prices, which can be luck. New prices will show.', 'USD',
    100000, '{orb-asia}', '{GOLD}', 0.0025, 0.05, 'order', 1, 1, 0, true)
ON CONFLICT (name) DO NOTHING;
