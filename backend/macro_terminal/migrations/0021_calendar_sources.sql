-- What MetaTrader's calendar does not have, written by calendar_sources.py and events.py.

ALTER TABLE econ_events ADD COLUMN gone_at timestamptz; -- Forex Factory took it out again

CREATE TABLE calendar_fills ( -- results that MetaTrader left empty, from the official source
    value_id bigint PRIMARY KEY REFERENCES calendar_values (id) ON DELETE CASCADE,
    actual double precision NOT NULL, -- in the same unit as calendar_values
    source text NOT NULL,
    taken_at timestamptz NOT NULL
);

CREATE TABLE market_days ( -- when a stock market is closed, or closes early
    market text NOT NULL,
    day date NOT NULL,
    name text NOT NULL,
    closes time, -- in New York. Empty: closed the whole day
    PRIMARY KEY (market, day)
);

CREATE TABLE calendar_notes ( -- what a kind of event is and why it moves prices, written once
    currency text NOT NULL,
    name text NOT NULL,
    urdu text NOT NULL,
    english text NOT NULL,
    model text NOT NULL,
    written_at timestamptz NOT NULL,
    PRIMARY KEY (currency, name)
);

-- The first load, on 25 December 2026, forgot the two hours of the broker's clock for entries that
-- MetaTrader calls whole days. Some of them have a time anyway.
UPDATE calendar_values v SET event_time = v.event_time - interval '2 hours'
FROM calendar_events e WHERE e.id = v.event_id AND e.time_mode = 'date';
UPDATE calendar_changes c SET event_time = c.event_time - interval '2 hours'
FROM calendar_values v JOIN calendar_events e ON e.id = v.event_id
WHERE v.id = c.value_id AND e.time_mode = 'date';
