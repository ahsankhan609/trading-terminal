-- Temperatures of large American cities, for natural gas: what was measured, and what was forecast.
CREATE TABLE weather_seen (
    place text NOT NULL,
    day   date NOT NULL,
    mean  real NOT NULL,
    PRIMARY KEY (place, day)
);
COMMENT ON TABLE weather_seen IS 'the mean temperature of each UTC day, in degrees Celsius';

CREATE TABLE weather_forecasts (
    place    text NOT NULL,
    model    text NOT NULL CHECK (model IN ('gfs', 'ecmwf')),
    known_at timestamptz NOT NULL,
    day      date NOT NULL,
    mean     real NOT NULL,
    rebuilt  boolean NOT NULL,
    PRIMARY KEY (place, model, known_at, day)
);
COMMENT ON COLUMN weather_forecasts.known_at IS 'when this could be read at the latest';
COMMENT ON COLUMN weather_forecasts.rebuilt IS
    'true: of the runs of one past day, from the archive. false: as the app read it at that time';
