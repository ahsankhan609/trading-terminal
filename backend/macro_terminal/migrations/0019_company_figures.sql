-- What was known about a company on each day. A model that is tested on the past may only see
-- the figures of that time, and the old ones cannot be asked for later.
CREATE TABLE company_figures (
    instrument_id smallint NOT NULL REFERENCES instruments (id) ON DELETE CASCADE,
    day date NOT NULL, -- the American trading day that was over
    taken_at timestamptz NOT NULL,
    source text NOT NULL,
    figures jsonb NOT NULL,
    PRIMARY KEY (instrument_id, day)
);
