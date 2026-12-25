-- The alerts of the calendar that were given, so that a restart does not repeat them.
CREATE TABLE calendar_alerts (
    key text PRIMARY KEY, -- "soon:<time>", "result:<event>" or "morning:<date>"
    given_at timestamptz NOT NULL
);

CREATE TABLE calendar_forecasts ( -- forecasts that MetaTrader does not have
    value_id bigint PRIMARY KEY REFERENCES calendar_values (id) ON DELETE CASCADE,
    forecast double precision NOT NULL, -- in the same unit as calendar_values
    source text NOT NULL,
    taken_at timestamptz NOT NULL
);
