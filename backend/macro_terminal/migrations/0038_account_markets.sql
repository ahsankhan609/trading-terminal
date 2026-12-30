-- The instruments that a paper account trades, by trade_markets.symbol. Empty: all of them, also
-- those that are added later.
ALTER TABLE paper_accounts ADD COLUMN markets text[] NOT NULL DEFAULT '{}';
