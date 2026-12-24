-- Chart layouts that the user saved under a name: which charts, their timeframes and indicators.
CREATE TABLE chart_layouts (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name        text NOT NULL,
    content     jsonb NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX chart_layouts_name ON chart_layouts (lower(name));
