-- What the app did, from each start to its end, to find out later why something went wrong.
-- Keys, passwords, account numbers and personal paths are taken out before anything is written.
CREATE TABLE app_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at timestamptz NOT NULL,
    run text NOT NULL,              -- the same for everything between one start and its end
    level text NOT NULL,            -- info, warning or error
    area text NOT NULL,             -- app, action, page, usage, or the module it came from
    message text NOT NULL,
    details jsonb
);
CREATE INDEX ON app_log (at DESC, id DESC);
CREATE INDEX ON app_log (at DESC, id DESC) WHERE level <> 'info';
