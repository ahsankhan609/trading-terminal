-- Key figures, what traders expect of the Fed, positions of big traders, and the written reports.

ALTER TABLE macro_series DROP CONSTRAINT macro_series_provider_check;
ALTER TABLE macro_series ADD CHECK (provider IN ('fred', 'ecb', 'oecd', 'imf', 'yahoo'));
ALTER TABLE macro_series ADD COLUMN version text; -- what the source said about its last change

CREATE TABLE fomc_meetings ( -- the days on which the Fed decides, from its own page
    day date PRIMARY KEY
);

CREATE TABLE fed_futures ( -- 30-day Fed funds futures: 100 less the average rate of the month
    month date NOT NULL, -- its first day
    day date NOT NULL, -- of trading
    price double precision NOT NULL,
    PRIMARY KEY (month, day)
);

CREATE TABLE cot_reports (
    code text NOT NULL, -- of the market at the CFTC
    report_date date NOT NULL, -- the day of the positions
    open_interest double precision NOT NULL,
    seen_at timestamptz, -- when it was public. Empty for those from before this table
    PRIMARY KEY (code, report_date)
);

CREATE TABLE cot_positions (
    code text NOT NULL,
    report_date date NOT NULL,
    who text NOT NULL, -- "managed", "asset", "leveraged" and so on
    long double precision NOT NULL,
    short double precision NOT NULL,
    PRIMARY KEY (code, report_date, who),
    FOREIGN KEY (code, report_date) REFERENCES cot_reports ON DELETE CASCADE
);

CREATE TABLE macro_reports (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    written_at timestamptz NOT NULL,
    symbols text[] NOT NULL,
    model text NOT NULL,
    content jsonb NOT NULL, -- the text, in Urdu and English
    facts jsonb NOT NULL -- the numbers and news it was written from
);
