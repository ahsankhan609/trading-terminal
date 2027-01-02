-- An emergency stop beside those that work by close: a touch of 1.5 times the risk against a trade ends it at once.
UPDATE strategies SET changed_at = '2027-01-02 08:01:00+00' WHERE key = 'orb';
UPDATE strategy_lines SET removed_at = '2027-01-02 08:01:00+00'
    WHERE strategy = 'orb' AND removed_at IS NULL AND (
        text LIKE 'On older prices, with every stop by close%'
        OR text LIKE 'The trade is closed at the price of that close%'
        OR text LIKE 'A win with 1R only earns up to half%');
INSERT INTO strategy_lines (strategy, section, position, text, added_at) VALUES
    ('orb', 'Not proven', 20, 'On older prices, with every stop by close and an emergency stop at 1.5R, the results in New York were close to zero after costs for the six markets (0.00R) and the first 35 shares (+0.02R), and below zero for the other shares of the Nasdaq 100 (−0.07R). London was below zero too (−0.06R), and so was Forex: −0.06R for each of 330,000 trades from 2012 to August 2025, and −0.02R since then, even without a commission. Gold in Asia did best (+0.11R), but it was the best of many versions, which can be luck. That is why it only trades on paper. All trades together won 52% of the time and lost 0.06R on average.', '2027-01-02 08:01:00+00'),
    ('orb', 'Exit', 181, 'The trade is closed at the price of that close, which can be beyond the stop. So a loss is usually more than 1R: about 1.2R on average.', '2027-01-02 08:01:00+00'),
    ('orb', 'Exit', 182, 'Emergency stop: when the price touches 1.5R against the trade, all that is left of it is closed at once, without waiting for the close of the candle. It limits a loss to about 1.5R, and only a jump of the price over it, or a wide spread, can make it larger. After a half was closed at 1R it still holds, and the trade then ends at about −0.25R.', '2027-01-02 08:01:00+00'),
    ('orb', 'Size, and risk to reward', 280, 'A win with 1R only earns up to half of the risk, one past 1.5R usually more than that, sometimes much more. A loss costs all of it, and up to about 1.5 times as much when the candle closed beyond the stop or the emergency stop was touched.', '2027-01-02 08:01:00+00');

-- As in 0049, all signals are worked out again from their stored candles, and the accounts trade them in order.
DELETE FROM paper_trades;
UPDATE signals SET checked = at, moved_at = NULL, half = NULL, closed_at = NULL, exit = NULL,
    result = NULL, r = NULL, ran_at = NULL, trail = NULL;
