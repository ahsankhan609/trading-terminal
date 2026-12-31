-- At 1R a half of a trade is closed, which makes it a won trade, and the stop of the rest goes to the
-- entry. "half" replaces "even": 1R was reached, and the rest was stopped at the entry.
ALTER TABLE signals ADD half double precision;  -- what the first half was closed at
ALTER TABLE signals DROP CONSTRAINT signals_result_check;

ALTER TABLE paper_trades
    ADD half_at     timestamptz,       -- when the first half was closed
    ADD half_units  double precision,
    ADD half_exit   double precision,
    ADD half_paid   double precision,  -- its commission
    ADD half_profit double precision;  -- after its commission. Part of the balance from then on

-- What came before is worked out again by the new rule. All its candles are stored, so the next look
-- at the prices follows every signal from its start, and the accounts trade them again in order.
DELETE FROM paper_trades;
UPDATE signals SET checked = at, moved_at = NULL, closed_at = NULL, exit = NULL, result = NULL,
    r = NULL;
ALTER TABLE signals ADD CONSTRAINT signals_result_check
    CHECK (result IN ('win', 'half', 'loss', 'void'));
