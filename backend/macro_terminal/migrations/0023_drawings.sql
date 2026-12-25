-- What the user drew on the charts, the same in every timeframe of an instrument. Before, it was
-- only kept by the window of the app, which no backup has.
CREATE TABLE chart_drawings (
    instrument_id integer PRIMARY KEY REFERENCES instruments (id) ON DELETE CASCADE,
    shapes jsonb NOT NULL, -- the lowest first
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- Looks for new drawings. The one without a name is what a tool starts with.
CREATE TABLE drawing_templates (
    tool text NOT NULL,
    name text NOT NULL,
    content jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tool, name)
);
