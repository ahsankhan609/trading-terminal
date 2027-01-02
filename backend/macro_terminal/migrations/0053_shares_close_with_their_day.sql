-- Shares are never kept over a night. What is still open is closed when the session of its signal ends.
UPDATE strategies SET changed_at = '2027-01-02 10:30:00+00' WHERE key = 'orb';
UPDATE strategy_lines SET removed_at = '2027-01-02 10:30:00+00'
    WHERE strategy = 'orb' AND removed_at IS NULL AND (
        text LIKE 'On older prices, with every stop by close%'
        OR text LIKE 'A trade past 1.5R is closed at the end of the session at the latest.%'
        OR text LIKE 'A trade that has not reached 1.5R goes on after the session%'
        OR text LIKE 'All of this holds for every instrument and session. Shares are only%');
INSERT INTO strategy_lines (strategy, section, position, text, added_at) VALUES
    ('orb', 'Not proven', 20, 'On older prices, the results in New York were close to zero after costs for the six markets (0.00R) and the first 35 shares (0.00R), and below zero for the other shares of the Nasdaq 100 (−0.06R). London was below zero too (−0.06R), and so was Forex: −0.06R for each of 330,000 trades from 2012 to August 2025, and −0.02R since then, even without a commission. Gold in Asia did best (+0.11R), but it was the best of many versions, which can be luck. That is why it only trades on paper. All trades together won 51% of the time and lost 0.06R on average.', '2027-01-02 10:30:00+00'),
    ('orb', 'Exit', 225, 'A share is never kept over a night. What is still open is closed at the end of the day, at 16:00 in New York, or at 13:00 on short days, with a win or a loss. The next morning can open far beyond every stop.', '2027-01-02 10:30:00+00'),
    ('orb', 'Exit', 230, 'On all other instruments, a trade past 1.5R is closed at the end of the session at the latest. If it reaches 1.5R only on a later day, it is followed in the same way until that session ends.', '2027-01-02 10:30:00+00'),
    ('orb', 'Exit', 240, 'On all other instruments, a trade that has not reached 1.5R goes on after the session, also over a weekend.', '2027-01-02 10:30:00+00');

-- The signals of shares are worked out again from their stored candles, and the accounts trade all of them in order.
DELETE FROM paper_trades;
UPDATE signals SET checked = at, moved_at = NULL, half = NULL, closed_at = NULL, exit = NULL,
    result = NULL, r = NULL, ran_at = NULL, trail = NULL, ended_by = NULL, doubts = NULL
    WHERE market_id IN (SELECT id FROM trade_markets WHERE kind = 'share');
