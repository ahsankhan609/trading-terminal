-- At breakeven the rest of a trade is closed only by a candle that closes there, and no longer by a touch.
-- The results on older prices and the text of a strategy are in the database now, so that reports can use them.

CREATE TABLE strategies (
    key        text PRIMARY KEY,
    name       text NOT NULL,
    changed_at timestamptz NOT NULL  -- when its rules changed last
);
-- To change a rule: a new migration sets changed_at, and gives the old line the same removed_at and the
-- new one the same added_at. The page then marks both.
CREATE TABLE strategy_lines (
    id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    strategy   text NOT NULL REFERENCES strategies (key) ON DELETE CASCADE,
    section    text NOT NULL,
    position   integer NOT NULL,
    text       text NOT NULL,
    added_at   timestamptz,  -- NULL: from before this table
    removed_at timestamptz
);

-- One backtest for each strategy, that of its present rules. Without it the other two are empty.
CREATE TABLE backtests (
    strategy  text PRIMARY KEY REFERENCES strategies (key) ON DELETE CASCADE,
    rules     text NOT NULL,  -- SHA-256 of the program with the rules
    tested_at timestamptz NOT NULL
);
CREATE TABLE backtest_results (
    strategy text NOT NULL REFERENCES backtests (strategy) ON DELETE CASCADE,
    key      text NOT NULL,  -- period|session|side|group of the Dashboard, or by-market
    results  json NOT NULL,
    PRIMARY KEY (strategy, key)
);
CREATE TABLE backtest_trades (
    strategy  text NOT NULL REFERENCES backtests (strategy) ON DELETE CASCADE,
    market_id smallint NOT NULL REFERENCES trade_markets (id) ON DELETE CASCADE,
    session   text NOT NULL,
    day       date NOT NULL,      -- in the place of the session
    number    smallint NOT NULL,  -- which entry of the session
    side      smallint NOT NULL CHECK (side IN (-1, 1)),
    at        timestamptz NOT NULL,
    entry     double precision NOT NULL,
    stop      double precision NOT NULL,
    closed_at timestamptz NOT NULL,
    exit      double precision NOT NULL,
    moved_at  timestamptz,        -- 1R: a half was closed
    half      double precision,
    ran_at    timestamptz,        -- 1.5R
    result    text NOT NULL CHECK (result IN ('win', 'half', 'loss')),
    r         double precision NOT NULL,  -- after the spread, the nights and the commission
    box       real NOT NULL,      -- its height as a part of the price
    source    text NOT NULL CHECK (source IN ('icmarkets', 'fxcm')),
    PRIMARY KEY (strategy, market_id, session, day, number)
);

INSERT INTO strategies VALUES ('orb', 'Opening Range Breakout (ORB)', '2027-01-02 07:00:00+00');
INSERT INTO strategy_lines (strategy, section, position, text, added_at, removed_at) VALUES
    ('orb', 'The idea', 10, 'In the first 30 minutes after a market opens, buyers and sellers look for a price for the day. The high and low of that time make a box. The idea is that a 5-minute candle that closes outside this box shows who won, and that the price goes on in that direction. The strategy trades with the breakout, and says it was wrong when the price is back in the middle of the box. It is one strategy, traded in three sessions: Asia, London and New York.', NULL, NULL),
    ('orb', 'Not proven', 20, 'On older prices the results in New York were close to zero after costs for the six markets and the first 35 shares, and below zero for the other shares of the Nasdaq 100. London was below zero too, and so was Forex: −0.05R for each of 330,000 trades from 2012 to August 2025, and −0.01R since then, even without a commission. Gold in Asia did best, but it was the best of many versions, which can be luck. That is why it only trades on paper. If a candle reaches both the stop and 1R or 1.5R, the stop counts.', NULL, '2027-01-02 07:00:00+00'),
    ('orb', 'Not proven', 20, 'On older prices, with breakeven by close, the results in New York were close to zero after costs for the six markets (0.00R) and the first 35 shares (+0.01R), and below zero for the other shares of the Nasdaq 100 (−0.07R). London was below zero too (−0.06R), and so was Forex: −0.05R for each of 330,000 trades from 2012 to August 2025, and −0.01R since then, even without a commission. Gold in Asia did best (+0.12R), but it was the best of many versions, which can be luck. That is why it only trades on paper. If a candle reaches both the stop and 1R or 1.5R, the stop counts.', '2027-01-02 07:00:00+00', NULL),
    ('orb', 'The box', 30, 'Its high and low are those of the first 30 minutes of a session. Each session has a box of its own.', NULL, NULL),
    ('orb', 'The box', 40, 'For shares they are the prices of the exchange, read one minute after the box ends. All later prices are those of IC Markets.', NULL, NULL),
    ('orb', 'The box', 50, 'Asia and London have one from Monday to Friday. New York has one only on days on which American shares are traded.', NULL, NULL),
    ('orb', 'Buy: all of these', 60, 'The box is complete.', NULL, NULL),
    ('orb', 'Buy: all of these', 70, 'A 5-minute candle closes above the high of the box. A wick above it does not count.', NULL, NULL),
    ('orb', 'Buy: all of these', 80, 'That candle closes before the signals of the session end.', NULL, NULL),
    ('orb', 'Buy: all of these', 90, 'In New York, it is the first or second entry of the day.', NULL, NULL),
    ('orb', 'Sell: all of these', 100, 'The box is complete.', NULL, NULL),
    ('orb', 'Sell: all of these', 110, 'A 5-minute candle closes below the low of the box. A wick below it does not count.', NULL, NULL),
    ('orb', 'Sell: all of these', 120, 'That candle closes before the signals of the session end.', NULL, NULL),
    ('orb', 'Sell: all of these', 130, 'In New York, it is the first or second entry of the day.', NULL, NULL),
    ('orb', 'Next entry', 140, 'The price closed inside the box again, or on its other side.', NULL, NULL),
    ('orb', 'Next entry', 150, 'Then a candle closes outside the box again, on either side.', NULL, NULL),
    ('orb', 'Next entry', 160, 'It is a trade of its own, with its own risk. The one before may still be open.', NULL, NULL),
    ('orb', 'Next entry', 170, 'New York allows two entries, and the second only before the first has reached 1.5R. Asia and London have no limit.', NULL, NULL),
    ('orb', 'Exit', 180, 'Stop: the middle of the box (50%). A touch closes the whole trade.', NULL, NULL),
    ('orb', 'Exit', 190, 'At 1R, when the price has gone as far as the risk, a half is closed, and the stop of the rest moves to the entry. The trade counts as won: +0.5R when the rest is stopped at the entry, or a little less when the price jumps past it.', NULL, '2027-01-02 07:00:00+00'),
    ('orb', 'Exit', 190, 'At 1R, when the price has gone as far as the risk, a half is closed, and the stop of the rest moves to the entry (breakeven).', '2027-01-02 07:00:00+00', NULL),
    ('orb', 'Exit', 191, 'The rest is closed at breakeven only when a 5-minute candle closes at the entry or beyond it. A touch does not count. It is closed at the price of that close, so the trade makes +0.5R or a little less.', '2027-01-02 07:00:00+00', NULL),
    ('orb', 'Exit', 192, 'The middle of the box stays the last limit for the rest, and there a touch is enough. Then the rest loses what the first half earned, and the trade ends at 0R and does not count as won.', '2027-01-02 07:00:00+00', NULL),
    ('orb', 'Exit', 200, 'From 1.5R on the rest has no target and no fixed stop at 1R. A stop follows the best price at a distance of three times the average range of the last 14 candles (3 ATR), and never goes back.', NULL, NULL),
    ('orb', 'Exit', 210, 'Only a 5-minute candle that closes beyond the 3 ATR stop ends the trade, a touch does not. What counts is the price on the chart, for buys and sells, and where the stop was before that candle. So the rest can end far above 1R, but also a little below it.', NULL, NULL),
    ('orb', 'Exit', 220, 'The stop at the entry stays too, and there a touch is enough.', NULL, '2027-01-02 07:00:00+00'),
    ('orb', 'Exit', 220, 'The stop at the entry stays too, and there also only a close counts.', '2027-01-02 07:00:00+00', NULL),
    ('orb', 'Exit', 230, 'A trade past 1.5R is closed at the end of the session at the latest. If it reaches 1.5R only on a later day, it is followed in the same way until that session ends.', NULL, NULL),
    ('orb', 'Exit', 240, 'A trade that has not reached 1.5R goes on after the session, also over a weekend or company results.', NULL, NULL),
    ('orb', 'Exit', 250, 'All of this holds for every instrument and session. Shares are only checked while the American share market is open: a quote of the night does not end a trade.', NULL, NULL),
    ('orb', 'Size, and risk to reward', 260, 'Units = balance × 0.25% ÷ distance to the stop, rounded down to what IC Markets trades. An account can use another percentage.', NULL, NULL),
    ('orb', 'Size, and risk to reward', 270, 'A trade that cannot be split into two halves is skipped.', NULL, NULL),
    ('orb', 'Size, and risk to reward', 280, 'A win with 1R only earns half of the risk, one past 1.5R usually more than that, sometimes much more, and a loss costs all of it.', NULL, '2027-01-02 07:00:00+00'),
    ('orb', 'Size, and risk to reward', 280, 'A win with 1R only earns up to half of the risk, one past 1.5R usually more than that, sometimes much more, and a loss costs all of it.', '2027-01-02 07:00:00+00', NULL),
    ('orb', 'Size, and risk to reward', 290, 'Even prices that move by chance reach 1R before the stop in about half of the trades. So a win rate near 50% proves nothing: the average has to be above zero.', NULL, NULL),
    ('orb', 'Size, and risk to reward', 300, 'All open trades of an account together may risk 5%, unless the account says otherwise. A trade whose stop is at its entry counts as no risk.', NULL, '2027-01-02 07:00:00+00'),
    ('orb', 'Size, and risk to reward', 300, 'All open trades of an account together may risk 5%, unless the account says otherwise. A trade with a half closed at 1R counts as no risk, because that half pays for the rest.', '2027-01-02 07:00:00+00', NULL);

-- As in 0047, all signals are worked out again from their stored candles, and the accounts trade them in order.
DELETE FROM paper_trades;
UPDATE signals SET checked = at, moved_at = NULL, half = NULL, closed_at = NULL, exit = NULL,
    result = NULL, r = NULL, ran_at = NULL, trail = NULL;
