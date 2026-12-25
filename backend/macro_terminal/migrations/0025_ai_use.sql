-- How much each AI model was asked, and what prices did after the news that it rated.

CREATE TABLE ai_use (
    day date NOT NULL, -- in California, where the limits of Google start again at midnight
    model text NOT NULL,
    job text NOT NULL,
    answered integer NOT NULL DEFAULT 0,
    refused integer NOT NULL DEFAULT 0, -- busy, at its limit, or an error
    PRIMARY KEY (day, model, job)
);

CREATE TABLE ai_limits ( -- as the provider told them when they were reached
    model text PRIMARY KEY,
    a_day integer, -- requests
    reached_at timestamptz NOT NULL
);

CREATE TABLE news_moves ( -- kept for ever, also when the news is rated again
    news_id bigint NOT NULL REFERENCES news (id) ON DELETE CASCADE,
    instrument_id smallint NOT NULL REFERENCES instruments (id),
    model text NOT NULL, -- that gave the rating
    rating real NOT NULL, -- from -1 to +1
    published_at timestamptz NOT NULL,
    price double precision NOT NULL, -- just before the news
    after_hour double precision, -- prices too. Empty while the market was closed then
    after_day double precision,
    PRIMARY KEY (news_id, instrument_id)
);
