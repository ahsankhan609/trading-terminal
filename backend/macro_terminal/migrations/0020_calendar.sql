-- Our own copy of MetaTrader 5's economic calendar, written by calendar.py and kept for ever.
-- econ_events stays for Forex Factory, which gives texts instead of numbers.

CREATE TABLE calendar_events ( -- a kind of event, such as "CPI y/y" of the United States
    id bigint PRIMARY KEY, -- MetaTrader's own number
    country text NOT NULL,
    currency text NOT NULL,
    name text NOT NULL,
    code text NOT NULL,
    type text NOT NULL CHECK (type IN ('event', 'indicator', 'holiday')),
    sector text NOT NULL,
    frequency text NOT NULL,
    time_mode text NOT NULL, -- 'date': the whole day, 'tentative': the time is not certain
    unit text NOT NULL,
    multiplier text NOT NULL, -- the numbers are in thousands, millions, ...
    digits smallint NOT NULL,
    importance text NOT NULL CHECK (importance IN ('none', 'low', 'moderate', 'high')),
    source_url text NOT NULL
);

CREATE TABLE calendar_values ( -- one release of it
    id bigint PRIMARY KEY,
    event_id bigint NOT NULL REFERENCES calendar_events (id),
    event_time timestamptz NOT NULL, -- whole days: midnight UTC of the date
    period date, -- the month, quarter, ... that it describes
    revision smallint NOT NULL,
    actual double precision,
    forecast double precision,
    previous double precision,
    revised_previous double precision,
    impact text NOT NULL CHECK (impact IN ('na', 'positive', 'negative')), -- on its currency
    first_seen_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    gone_at timestamptz -- a coming event that MetaTrader took out again
);
CREATE INDEX calendar_values_time_idx ON calendar_values (event_time);
CREATE INDEX calendar_values_event_idx ON calendar_values (event_id, event_time);

-- What was known when. Releases that were already over at the first load have no row here:
-- when their numbers became known was not seen.
CREATE TABLE calendar_changes (
    value_id bigint NOT NULL REFERENCES calendar_values (id) ON DELETE CASCADE,
    seen_at timestamptz NOT NULL,
    event_time timestamptz NOT NULL,
    actual double precision,
    forecast double precision,
    previous double precision,
    revised_previous double precision,
    gone boolean NOT NULL,
    PRIMARY KEY (value_id, seen_at)
);

CREATE TABLE calendar_files ( -- those that are loaded, so that a start does not read them again
    name text PRIMARY KEY,
    written_at timestamptz NOT NULL
);
