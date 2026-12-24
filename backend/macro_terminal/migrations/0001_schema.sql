-- Every timestamp is timestamptz (stored in UTC). Display timezone is a UI setting.
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE settings (
    key         text PRIMARY KEY,
    value       jsonb NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- prices
CREATE TABLE instruments (
    id                smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    symbol            text NOT NULL UNIQUE,
    name              text NOT NULL,
    asset_class       text NOT NULL CHECK (asset_class IN ('metal', 'energy', 'index', 'fx', 'rate')),
    is_reference      boolean NOT NULL DEFAULT false,  -- shown for context, not traded
    price_decimals    smallint NOT NULL,
    capital_epic      text UNIQUE,                     -- filled once verified via GET /markets
    epic_verified_at  timestamptz,
    yfinance_symbol   text,
    aliases           text[] NOT NULL DEFAULT '{}',
    sort_order        smallint NOT NULL
);

-- Native Capital.com timeframes only. 2m/3m/10m/2h/6h/12h and 1M are aggregates.
CREATE TABLE candles (
    instrument_id  smallint NOT NULL REFERENCES instruments (id),
    timeframe      text NOT NULL CHECK (timeframe IN ('1m', '5m', '15m', '30m', '1h', '4h', '1d', '1w')),
    ts             timestamptz NOT NULL,               -- candle open time
    bid_open       double precision NOT NULL,
    bid_high       double precision NOT NULL,
    bid_low        double precision NOT NULL,
    bid_close      double precision NOT NULL,
    ask_open       double precision,                   -- null when the source has no ask (yfinance)
    ask_high       double precision,
    ask_low        double precision,
    ask_close      double precision,
    volume         double precision,                   -- broker volume, not exchange volume
    source         text NOT NULL DEFAULT 'capital',
    PRIMARY KEY (instrument_id, timeframe, ts)
) WITH (
    tsdb.hypertable,
    tsdb.partition_column = 'ts',
    tsdb.chunk_interval = '1 month',
    tsdb.create_default_indexes = false,
    tsdb.segmentby = 'instrument_id, timeframe',
    tsdb.orderby = 'ts DESC'
);
-- Creating a hypertable this way may add its own policy; replace it with ours.
CALL remove_columnstore_policy('candles', if_exists => true);
CALL add_columnstore_policy('candles', after => INTERVAL '3 months');

-- ------------------------------------------------------------------ news
CREATE TABLE news (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    published_at  timestamptz NOT NULL,
    ingested_at   timestamptz NOT NULL DEFAULT now(),
    title         text NOT NULL,
    body          text,
    url           text UNIQUE,
    publisher     text,
    author        text,
    source_api    text NOT NULL,
    language      text NOT NULL DEFAULT 'en',
    content_hash  text NOT NULL UNIQUE,
    sentiment     real CHECK (sentiment BETWEEN -1 AND 1),
    raw           jsonb
);
CREATE INDEX news_published_idx ON news (published_at DESC);

CREATE TABLE news_instruments (
    news_id        bigint NOT NULL REFERENCES news (id) ON DELETE CASCADE,
    instrument_id  smallint NOT NULL REFERENCES instruments (id),
    relevance      real CHECK (relevance BETWEEN 0 AND 1),
    sentiment      real CHECK (sentiment BETWEEN -1 AND 1),
    PRIMARY KEY (news_id, instrument_id)
);
CREATE INDEX news_instruments_instrument_idx ON news_instruments (instrument_id, news_id DESC);

-- ------------------------------------------------------------- knowledge
CREATE TABLE documents (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind             text NOT NULL CHECK (kind IN ('x_post', 'x_thread', 'article', 'pdf', 'note')),
    title            text,
    author           text,
    publisher        text,
    url              text,
    published_at     timestamptz,
    captured_at      timestamptz NOT NULL DEFAULT now(),
    body             text NOT NULL,
    content_hash     text NOT NULL UNIQUE,
    tags             text[] NOT NULL DEFAULT '{}',
    metadata         jsonb NOT NULL DEFAULT '{}',
    embedding        vector,           -- dimension and index are fixed when the model is chosen (Phase 5)
    embedding_model  text
);
CREATE INDEX documents_captured_idx ON documents (captured_at DESC);
CREATE INDEX documents_tags_idx ON documents USING gin (tags);

CREATE TABLE media (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id  bigint NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    path         text NOT NULL,        -- relative to the media folder; the file lives on disk
    sha256       text NOT NULL,
    mime_type    text,
    source_url   text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (document_id, sha256)
);

CREATE TABLE kg_entities (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind         text NOT NULL CHECK (kind IN ('central_bank', 'indicator', 'factor', 'instrument', 'person', 'concept')),
    name         text NOT NULL,
    aliases      text[] NOT NULL DEFAULT '{}',
    description  text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (kind, name)
);

CREATE TABLE kg_relations (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id    bigint NOT NULL REFERENCES kg_entities (id) ON DELETE CASCADE,
    target_id    bigint NOT NULL REFERENCES kg_entities (id) ON DELETE CASCADE,
    relation     text NOT NULL CHECK (relation IN ('affects', 'inverse_of', 'mentions', 'causes')),
    document_id  bigint REFERENCES documents (id) ON DELETE SET NULL,  -- the evidence
    evidence     text,
    status       text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'approved', 'rejected')),
    observed_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (source_id <> target_id)
);
CREATE INDEX kg_relations_source_idx ON kg_relations (source_id);
CREATE INDEX kg_relations_target_idx ON kg_relations (target_id);

-- ----------------------------------------------------------------- macro
CREATE TABLE econ_events (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source         text NOT NULL,
    event_time     timestamptz NOT NULL,
    currency       text NOT NULL,
    title          text NOT NULL,
    impact         text NOT NULL CHECK (impact IN ('high', 'medium', 'low', 'holiday')),
    forecast       text,               -- as published, e.g. "0.3%" or "215K"
    previous       text,
    actual         text,
    first_seen_at  timestamptz NOT NULL DEFAULT now(),
    last_seen_at   timestamptz NOT NULL DEFAULT now(),
    raw            jsonb,
    UNIQUE (source, currency, title, event_time)
);
CREATE INDEX econ_events_time_idx ON econ_events (event_time);

CREATE TABLE macro_series (
    id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    provider   text NOT NULL CHECK (provider IN ('fred', 'ecb', 'oecd', 'imf')),
    code       text NOT NULL,
    title      text NOT NULL,
    country    text,
    units      text,
    frequency  text,
    UNIQUE (provider, code)
);

-- One row per revision, so a backtest can ask "what was known on day X?"
CREATE TABLE macro_observations (
    series_id    integer NOT NULL REFERENCES macro_series (id) ON DELETE CASCADE,
    obs_date     date NOT NULL,        -- the period the value describes
    released_on  date NOT NULL,        -- the day this value became public
    value        double precision,
    PRIMARY KEY (series_id, obs_date, released_on)
);

CREATE TABLE fedwatch_snapshots (
    snapshot_date    date NOT NULL,
    meeting_date     date NOT NULL,
    target_low_bps   smallint NOT NULL,
    target_high_bps  smallint NOT NULL,
    probability      real NOT NULL CHECK (probability BETWEEN 0 AND 1),
    source           text NOT NULL,
    PRIMARY KEY (snapshot_date, meeting_date, target_low_bps),
    CHECK (target_high_bps > target_low_bps)
);
