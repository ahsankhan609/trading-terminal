-- What a browser keeps of the user's choices, such as open charts and their indicators. Here they
-- are in the backups too, and another browser or computer shows the same.
CREATE TABLE browser_choices (
    key text PRIMARY KEY,
    value text NOT NULL,
    changed_at timestamptz NOT NULL DEFAULT now()
);
