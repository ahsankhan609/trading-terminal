-- Whole articles from the websites that let programs read them, and news that the user keeps.

ALTER TABLE news
    ADD COLUMN whole boolean NOT NULL DEFAULT false, -- `body` is the whole article
    ADD COLUMN fetched_at timestamptz, -- when its page was read, or found to be closed to programs
    ADD COLUMN found_through text, -- such as Yahoo, which only links to the website
    ADD COLUMN text_of bigint REFERENCES news (id) ON DELETE SET NULL, -- the same story, with text
    ADD COLUMN rated_from text CHECK (rated_from IN ('article', 'summary', 'headline')),
    ADD COLUMN saved_at timestamptz,
    ADD COLUMN note text;

-- These sources always gave whole articles.
UPDATE news SET whole = true, fetched_at = now()
WHERE length(body) >= 400 AND source_api IN
    ('investinglive', 'benzinga', 'mining', 'beincrypto', 'cryptonews', 'bitcoinmagazine');

CREATE INDEX news_unfetched_idx ON news (published_at DESC) WHERE fetched_at IS NULL;
CREATE INDEX news_text_of_idx ON news (text_of) WHERE text_of IS NOT NULL;
CREATE INDEX news_saved_idx ON news (saved_at DESC) WHERE saved_at IS NOT NULL;
