-- Daily prices that models learn from: the shares of the Nasdaq 100, also those that left it, stock
-- indices, and what moves them. They are apart from `candles`, so they are in no chart, watchlist,
-- search or news.
CREATE TABLE study_series (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    symbol text NOT NULL, -- the American ticker, or our own name
    kind text NOT NULL CHECK (kind IN ('share', 'index', 'factor')),
    name text NOT NULL,
    yahoo_symbol text NOT NULL,
    broker_symbol text, -- at IC Markets. Empty when it has none
    yahoo_at timestamptz, -- when Yahoo was read last
    broker_at timestamptz, -- and IC Markets
    problem text, -- why it has no prices to learn from
    UNIQUE (kind, symbol)
);

CREATE TABLE index_members ( -- of the Nasdaq 100
    series_id integer NOT NULL REFERENCES study_series ON DELETE CASCADE,
    joined date NOT NULL, -- the first day, or -infinity when it was there before the list begins
    gone date, -- the first day without it
    PRIMARY KEY (series_id, joined)
);

CREATE TABLE study_prices (
    series_id integer NOT NULL REFERENCES study_series ON DELETE CASCADE,
    source text NOT NULL CHECK (source IN ('yahoo', 'icmarkets')), -- never mixed in one calculation
    day date NOT NULL, -- of trading, where the market is
    open double precision NOT NULL, -- as if all later splits had already happened
    high double precision NOT NULL,
    low double precision NOT NULL,
    close double precision NOT NULL,
    volume double precision,
    dividend double precision, -- paid to those who owned it the day before
    PRIMARY KEY (series_id, source, day)
);
