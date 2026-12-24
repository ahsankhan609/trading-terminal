-- News about cryptocurrencies, kept even while none of them is in the watchlist.
ALTER TABLE news ADD COLUMN crypto boolean NOT NULL DEFAULT false;
UPDATE news SET crypto = true
WHERE source_api = 'cointelegraph'
   OR title ~* '\m(bitcoin|ethereum|crypto\w*|stablecoins?|blockchain|altcoins?|dogecoin|coinbase|binance)\M';
CREATE INDEX news_crypto_idx ON news (published_at DESC) WHERE crypto;

-- How far back the older news of a source is loaded.
CREATE TABLE news_history (
    source   text PRIMARY KEY,
    back_to  timestamptz NOT NULL,
    done     boolean NOT NULL DEFAULT false
);
