-- What the models predicted from the prices in 0029, with everything they saw, and what came true.
-- A row of these tables never changes: a prediction that could be corrected later proves nothing.

CREATE TABLE study_versions ( -- Logistic, LightGBM and both together, that learned at the same time
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind text NOT NULL CHECK (kind IN ('share', 'index')), -- of what they predict
    live boolean NOT NULL, -- false: a test of a past year, with models that saw only years before it
    number integer NOT NULL, -- 1, 2, 3 of the live ones, or the year of the test
    learned_until date NOT NULL, -- the last day they learned from
    learned_at timestamptz NOT NULL DEFAULT now(),
    rows integer NOT NULL, -- that they learned from
    facts text[] NOT NULL, -- the names of the facts, in the order of the numbers below
    usual real[] NOT NULL, -- how often it went up before, for each target of study_backtest.py
    models bytea, -- to predict with. Only of the live ones
    UNIQUE (kind, live, number)
);

CREATE TABLE study_moments ( -- one instrument at the end of one day, as the models saw it
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    series_id integer NOT NULL REFERENCES study_series,
    version_id integer NOT NULL REFERENCES study_versions,
    live boolean NOT NULL, -- as in study_versions
    day date NOT NULL, -- the close that it starts from, where the market is
    made_at timestamptz NOT NULL DEFAULT now(),
    close double precision NOT NULL,
    seen real[] NOT NULL, -- the facts. NaN: there was none
    more jsonb NOT NULL DEFAULT '{}', -- known then, but not used by the models yet
    UNIQUE (series_id, day, live)
);
CREATE INDEX study_moments_day ON study_moments (day DESC, series_id);

CREATE TABLE study_predictions (
    moment_id bigint NOT NULL REFERENCES study_moments,
    ahead smallint NOT NULL CHECK (ahead IN (1, 2, 3)), -- trading days
    against boolean NOT NULL, -- compared with the Nasdaq 100, instead of up or down
    method smallint NOT NULL CHECK (method IN (1, 2, 3)), -- Logistic, LightGBM + Logistic, LightGBM
    chance real NOT NULL, -- of going up, or of being better
    low real NOT NULL, -- 8 of 10 results should be between these, as logarithms
    high real NOT NULL,
    reasons smallint[] NOT NULL, -- the strongest first: places in study_versions.facts
    weights real[] NOT NULL, -- what each of them added to the odds
    PRIMARY KEY (moment_id, against, ahead, method)
);

CREATE TABLE study_results (
    moment_id bigint NOT NULL REFERENCES study_moments,
    ahead smallint NOT NULL,
    day date NOT NULL, -- the close that decided it
    move real NOT NULL, -- as a logarithm, with dividends
    other real, -- that of the Nasdaq 100
    late boolean NOT NULL, -- made after the next session had begun, so it does not count
    judged_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (moment_id, ahead)
);

CREATE TABLE study_missed ( -- days without a prediction. It is never made afterwards
    series_id integer NOT NULL REFERENCES study_series,
    day date NOT NULL,
    reason text NOT NULL,
    noted_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (series_id, day)
);

CREATE TABLE study_notes ( -- the user's own
    moment_id bigint PRIMARY KEY REFERENCES study_moments,
    note text NOT NULL,
    changed_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE study_test_days ( -- all tests since 2013, added up for each day
    kind text NOT NULL,
    day date NOT NULL,
    against boolean NOT NULL,
    ahead smallint NOT NULL,
    method smallint NOT NULL,
    count integer NOT NULL,
    hits integer NOT NULL, -- of the direction
    usual_hits integer NOT NULL, -- of the usual direction
    error real NOT NULL, -- sum of the squared errors of the chances
    usual_error real NOT NULL,
    inside integer NOT NULL, -- results inside the range
    spread real, -- the best fifth less the worst fifth, in its own order
    PRIMARY KEY (kind, against, ahead, method, day)
);

CREATE TABLE study_test_chances ( -- what the chances said, and what came true, in the same tests
    kind text NOT NULL,
    year smallint NOT NULL,
    against boolean NOT NULL,
    ahead smallint NOT NULL,
    method smallint NOT NULL,
    step smallint NOT NULL, -- 0 is a chance of 0 to 5 %, 19 one of 95 to 100 %
    count integer NOT NULL,
    said real NOT NULL, -- their average
    came_true integer NOT NULL,
    PRIMARY KEY (kind, against, ahead, method, year, step)
);

CREATE FUNCTION study_stays() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'a prediction and its result are never changed';
END $$;
CREATE FUNCTION study_now() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.made_at := clock_timestamp(); -- whatever was asked for
    RETURN NEW;
END $$;
CREATE TRIGGER stays BEFORE UPDATE ON study_moments FOR EACH ROW EXECUTE FUNCTION study_stays();
CREATE TRIGGER stays BEFORE UPDATE ON study_predictions FOR EACH ROW EXECUTE FUNCTION study_stays();
CREATE TRIGGER stays BEFORE UPDATE ON study_results FOR EACH ROW EXECUTE FUNCTION study_stays();
CREATE TRIGGER kept BEFORE DELETE ON study_moments
    FOR EACH ROW WHEN (OLD.live) EXECUTE FUNCTION study_stays();
CREATE TRIGGER now BEFORE INSERT ON study_moments
    FOR EACH ROW WHEN (NEW.live) EXECUTE FUNCTION study_now();
