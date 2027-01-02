-- A share without any exit so far is kept over the night. Only one that has reached 1R is closed with its day.
UPDATE strategies SET changed_at = '2027-01-02 11:50:00+00' WHERE key = 'orb';
UPDATE strategy_lines SET removed_at = '2027-01-02 11:50:00+00'
    WHERE strategy = 'orb' AND removed_at IS NULL AND (
        text LIKE 'On older prices, the results in New York%'
        OR text LIKE 'A share is never kept over a night.%'
        OR text LIKE 'On all other instruments, a trade past 1.5R%'
        OR text LIKE 'On all other instruments, a trade that has not%');
INSERT INTO strategy_lines (strategy, section, position, text, added_at) VALUES
    ('orb', 'Not proven', 20, 'On older prices, the results in New York were close to zero after costs for the six markets (0.00R) and the first 35 shares (+0.02R), and below zero for the other shares of the Nasdaq 100 (−0.07R). London was below zero too (−0.06R), and so was Forex: −0.06R for each of 330,000 trades from 2012 to August 2025, and −0.02R since then, even without a commission. Gold in Asia did best (+0.11R), but it was the best of many versions, which can be luck. That is why it only trades on paper. All trades together won 52% of the time and lost 0.06R on average.', '2027-01-02 11:50:00+00'),
    ('orb', 'Exit', 225, 'The end of a session is no exit by itself. It only closes a trade that has earned something: a share that has reached 1R, where a half was closed, and any other instrument that has reached 1.5R. Shares end at 16:00 in New York, or at 13:00 on short days.', '2027-01-02 11:50:00+00'),
    ('orb', 'Exit', 230, 'A trade that has reached no exit yet goes on in the next session, also over a weekend. If it gets there only on a later day, it is followed in the same way and closed at the end of that session.', '2027-01-02 11:50:00+00'),
    ('orb', 'Exit', 240, 'Over a night a share can open far beyond the emergency stop, and no stop can prevent that. The trade is then closed at the price of the opening. On older prices 2% of the trades of shares lost more than 2R, and the worst one 22.6R. An opening in favour can win as much.', '2027-01-02 11:50:00+00');

-- The signals of shares are worked out again from their stored candles, and the accounts trade all of them in order.
DELETE FROM paper_trades;
UPDATE signals SET checked = at, moved_at = NULL, half = NULL, closed_at = NULL, exit = NULL,
    result = NULL, r = NULL, ran_at = NULL, trail = NULL, ended_by = NULL, doubts = NULL
    WHERE market_id IN (SELECT id FROM trade_markets WHERE kind = 'share');
