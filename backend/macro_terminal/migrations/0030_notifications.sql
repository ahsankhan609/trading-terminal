-- Every alert the app gave, so that those from when no page was open can be read later.
CREATE TABLE notifications (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at timestamptz NOT NULL DEFAULT now(),
    title text NOT NULL,
    lines text[] NOT NULL,
    about text NOT NULL, -- what a click opens, such as news:12, event:v34, macro:fed or tasks
    seen boolean NOT NULL DEFAULT false
);
CREATE INDEX ON notifications (at);
