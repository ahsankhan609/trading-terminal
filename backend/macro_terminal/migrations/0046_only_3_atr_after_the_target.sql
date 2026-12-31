-- From 1.5R on, only the stop that follows the price at 3 ATR ends a trade, and no longer a touch of 1R.
-- A trade that reaches 1.5R after its session is followed until the end of the next one. As in 0040,
-- all signals are worked out again from their stored candles, and the accounts trade them in order.
DELETE FROM paper_trades;
UPDATE signals SET checked = at, moved_at = NULL, half = NULL, closed_at = NULL, exit = NULL,
    result = NULL, r = NULL, ran_at = NULL, trail = NULL;
