-- ORB looks at ten currency pairs in all three sessions, and a new account without a limit for all open
-- trades takes them. Seven of them were only there as exchange rates until now.
ALTER TABLE trade_markets
    DROP CONSTRAINT trade_markets_kind_check,
    ADD CONSTRAINT trade_markets_kind_check
        CHECK (kind IN ('share', 'index', 'metal', 'energy', 'fx', 'rate')),
    ADD COLUMN quote text NOT NULL DEFAULT 'USD',   -- the currency of its price
    -- For candles without a recorded spread. MT5 stores 0 in most candles of these pairs, which is less
    -- than the truth, and the candle before can be that of the night, with a spread 30 times as wide.
    ADD COLUMN usual_spread double precision;
UPDATE trade_markets SET quote = 'JPY' WHERE symbol = 'USDJPY';

-- A night costs this part of the price, and the usual spread is the average of the ticks in all three
-- sessions. Both were read at IC Markets on 2 January 2027.
INSERT INTO trade_markets (symbol, broker_symbol, name, kind, decimals, night_buy, night_sell,
    unit_step, quote, usual_spread) VALUES
    ('EURUSD', 'EURUSD', 'EUR / USD', 'fx', 5, 0.00006919, -0.00000692, 1000, 'USD', 0.000006),
    ('GBPUSD', 'GBPUSD', 'GBP / USD', 'fx', 5, 0.00003857, 0.00002519, 1000, 'USD', 0.000019),
    ('AUDUSD', 'AUDUSD', 'AUD / USD', 'fx', 5, -0.00000787, 0.00002498, 1000, 'USD', 0.000007),
    ('USDCHF', 'USDCHF', 'USD / CHF', 'fx', 5, -0.00008429, 0.00016704, 1000, 'CHF', 0.000007),
    ('USDCAD', 'USDCAD', 'USD / CAD', 'fx', 5, -0.00002794, 0.00008690, 1000, 'CAD', 0.000018),
    ('EURJPY', 'EURJPY', 'EUR / JPY', 'fx', 3, -0.00002565, 0.00006340, 1000, 'JPY', 0.0078),
    ('GBPJPY', 'GBPJPY', 'GBP / JPY', 'fx', 3, -0.00004751, 0.00010537, 1000, 'JPY', 0.0086),
    ('AUDJPY', 'AUDJPY', 'AUD / JPY', 'fx', 3, -0.00007268, 0.00012210, 1000, 'JPY', 0.0041),
    ('CHFJPY', 'CHFJPY', 'CHF / JPY', 'fx', 3, 0.00006139, -0.00002593, 1000, 'JPY', 0.0076),
    ('CADJPY', 'CADJPY', 'CAD / JPY', 'fx', 3, -0.00001765, 0.00005214, 1000, 'JPY', 0.0041)
ON CONFLICT (symbol) DO UPDATE SET kind = 'fx', night_buy = excluded.night_buy,
    night_sell = excluded.night_sell, unit_step = excluded.unit_step, quote = excluded.quote,
    usual_spread = excluded.usual_spread;

INSERT INTO paper_accounts (name, notes, currency, start_balance, sessions, markets, risk,
    most_risk, commission, commission_buy, commission_sell, slippage, nights)
VALUES ('Forex', 'ORB on ten currency pairs in all three sessions, without a limit for all open trades.'
        ' No commission, only the spread.', 'USD', 100000, '{asia,london,new-york}',
        '{EURUSD,GBPUSD,AUDUSD,USDCHF,USDCAD,EURJPY,GBPJPY,AUDJPY,CHFJPY,CADJPY}',
        0.0025, 1, 'order', 0, 0, 0, true)
ON CONFLICT (name) DO NOTHING;

-- The stop that follows the price at 3 ATR ends a trade only when a candle closes beyond it on the
-- chart, also for a sell, and beyond where it was before that candle. As in 0046, all signals are
-- worked out again from their stored candles, and the accounts trade them in order.
DELETE FROM paper_trades;
UPDATE signals SET checked = at, moved_at = NULL, half = NULL, closed_at = NULL, exit = NULL,
    result = NULL, r = NULL, ran_at = NULL, trail = NULL;
