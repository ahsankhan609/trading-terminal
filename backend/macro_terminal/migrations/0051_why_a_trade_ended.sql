-- Why each trade ended, and the price of its emergency stop, for signals and for trades on older prices.
-- The factor 1.5 is EMERGENCY in orb.py. A test compares the two.
ALTER TABLE signals
    ADD COLUMN emergency double precision GENERATED ALWAYS AS (entry - 1.5 * (entry - stop)) STORED,
    ADD COLUMN ended_by text CHECK (ended_by IN ('stop', 'emergency', 'breakeven', 'trail', 'session', 'split'));
-- The trades on older prices are filled in by research/orb/store.py.
ALTER TABLE backtest_trades
    ADD COLUMN emergency double precision GENERATED ALWAYS AS (entry - 1.5 * (entry - stop)) STORED,
    ADD COLUMN ended_by text CHECK (ended_by IN ('stop', 'emergency', 'breakeven', 'trail', 'session'));

-- The rules are the same. All signals are worked out again only to learn why they ended.
DELETE FROM paper_trades;
UPDATE signals SET checked = at, moved_at = NULL, half = NULL, closed_at = NULL, exit = NULL,
    result = NULL, r = NULL, ran_at = NULL, trail = NULL, ended_by = NULL;
ALTER TABLE signals ADD CHECK ((closed_at IS NULL) = (ended_by IS NULL));
