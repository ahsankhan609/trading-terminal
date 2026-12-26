-- News about every instrument of the broker, and the same story from several websites only once.

ALTER TABLE news
    ADD COLUMN linked_at timestamptz, -- when it was compared with all instruments of the broker
    ADD COLUMN story bigint REFERENCES news (id) ON DELETE SET NULL; -- the first item that told it

CREATE INDEX news_unlinked_idx ON news (id) WHERE linked_at IS NULL;
CREATE INDEX news_story_idx ON news (story) WHERE story IS NOT NULL;

-- False: the news only moves the price, such as a decision of the Fed for gold.
ALTER TABLE news_instruments ADD COLUMN direct boolean NOT NULL DEFAULT false;
UPDATE instruments SET news_tagged_at = NULL WHERE in_watchlist; -- finds out which ones are

-- Instruments of the broker that news was about, whether they are in the watchlist or not.
CREATE TABLE news_symbols (
    symbol text PRIMARY KEY, -- the broker's name
    name text NOT NULL,
    asset_class text NOT NULL,
    same text[] NOT NULL -- all names of the same thing: Apple is AAPL.NAS and AAPL.NAS-24
);

CREATE TABLE news_links (
    news_id bigint NOT NULL REFERENCES news (id) ON DELETE CASCADE,
    symbol text NOT NULL REFERENCES news_symbols (symbol) ON UPDATE CASCADE,
    place smallint NOT NULL, -- in the headline, from the left
    PRIMARY KEY (news_id, symbol)
);

CREATE INDEX news_links_symbol_idx ON news_links (symbol, news_id DESC);
