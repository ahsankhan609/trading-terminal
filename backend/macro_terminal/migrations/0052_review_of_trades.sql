-- Trades that deserve a second look, and what the user decided about them.
-- The reasons come from the engine (doubts in engine/src/lib.rs): hair, order, hole, size, spread, entry.
-- NULL: not looked at yet. The app then asks the engine, so a new rule has to set it to NULL again.
ALTER TABLE signals ADD COLUMN doubts text[];
ALTER TABLE backtest_trades ADD COLUMN doubts text[] NOT NULL DEFAULT '{}';
CREATE INDEX backtest_trades_doubted ON backtest_trades (at DESC) WHERE doubts <> '{}';

-- By the trade and not by its row: signals and backtests are worked out again after every new rule.
CREATE TABLE trade_reviews (
    strategy    text NOT NULL REFERENCES strategies (key),
    market_id   smallint NOT NULL REFERENCES trade_markets (id),
    session     text NOT NULL CHECK (session IN ('asia', 'london', 'new-york')),
    at          timestamptz NOT NULL,
    verdict     text NOT NULL CHECK (verdict IN ('right', 'wrong')),
    note        text NOT NULL DEFAULT '' CHECK (length(note) <= 500),
    -- What was judged. When a new rule gives another result, the trade has to be looked at again.
    ended_by    text NOT NULL,
    r           double precision NOT NULL,
    reviewed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (strategy, market_id, session, at)
);
