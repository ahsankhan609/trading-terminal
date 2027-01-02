-- The stop in the middle of the box works by close too, as those at breakeven and at 3 ATR: a touch does not end a trade.
UPDATE strategies SET changed_at = '2027-01-02 07:28:00+00' WHERE key = 'orb';
UPDATE strategy_lines SET removed_at = '2027-01-02 07:28:00+00'
    WHERE strategy = 'orb' AND removed_at IS NULL AND (
        text LIKE 'On older prices, with breakeven by close%'
        OR text LIKE 'Stop: the middle of the box (50\%). A touch%'
        OR text LIKE 'The middle of the box stays the last limit%'
        OR text LIKE 'A win with 1R only earns up to half%'
        OR text LIKE 'All open trades of an account together may risk 5\%%');
INSERT INTO strategy_lines (strategy, section, position, text, added_at) VALUES
    ('orb', 'Not proven', 20, 'On older prices, with every stop by close, the results in New York were close to zero after costs for the six markets (0.00R) and the first 35 shares (+0.02R), and below zero for the other shares of the Nasdaq 100 (−0.06R). London was below zero too (−0.08R), and so was Forex: −0.07R for each of 330,000 trades from 2012 to August 2025, and −0.02R since then, even without a commission. Gold in Asia did best (+0.12R), but it was the best of many versions, which can be luck. That is why it only trades on paper. The win rate rose from 46% to 52%, but the average of all trades fell from −0.05R to −0.06R, because losses are larger.', '2027-01-02 07:28:00+00'),
    ('orb', 'Exit', 180, 'Stop: the middle of the box (50%). Only a 5-minute candle that closes there or beyond it closes the trade. A touch does not count, and the trade goes on.', '2027-01-02 07:28:00+00'),
    ('orb', 'Exit', 181, 'The trade is closed at the price of that close, which can be beyond the stop. So a loss is usually more than 1R: about 1.3R on average, and sometimes much more.', '2027-01-02 07:28:00+00'),
    ('orb', 'Exit', 192, 'When that close is at the middle of the box or beyond it, the rest takes all that the first half earned. The trade then ends at 0R or less, and does not count as won.', '2027-01-02 07:28:00+00'),
    ('orb', 'Size, and risk to reward', 280, 'A win with 1R only earns up to half of the risk, one past 1.5R usually more than that, sometimes much more. A loss costs all of it, and more when the candle closed beyond the stop.', '2027-01-02 07:28:00+00'),
    ('orb', 'Size, and risk to reward', 300, 'All open trades of an account together may risk 5%, unless the account says otherwise. The limit counts the distance to the stop, and not that a candle can close beyond it. A trade with a half closed at 1R counts as no risk.', '2027-01-02 07:28:00+00');

-- As in 0048, all signals are worked out again from their stored candles, and the accounts trade them in order.
DELETE FROM paper_trades;
UPDATE signals SET checked = at, moved_at = NULL, half = NULL, closed_at = NULL, exit = NULL,
    result = NULL, r = NULL, ran_at = NULL, trail = NULL;
