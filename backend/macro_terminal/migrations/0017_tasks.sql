-- What the background tasks did in the last days. Older rows are removed.
CREATE TABLE task_counts (
    task text NOT NULL,
    hour timestamptz NOT NULL,
    done integer NOT NULL,
    PRIMARY KEY (task, hour)
);

CREATE TABLE task_problems (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task text NOT NULL,
    message text NOT NULL,
    started_at timestamptz NOT NULL,
    ended_at timestamptz
);
CREATE INDEX ON task_problems (started_at DESC);

-- Jobs that run once a day, such as the backup.
CREATE TABLE task_runs (
    task text PRIMARY KEY,
    last_ok timestamptz,
    result jsonb
);
