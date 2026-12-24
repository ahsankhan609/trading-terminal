-- IC Markets has nothing before 20 March 2023, and MetaQuotes starts late for some instruments
-- (US100 in July 2022) or has none (NZDUSD, XNGUSD). Yahoo has many more years of daily candles.
-- Like the MetaQuotes ones, they stay in rows of their own, out of sight, and are never mixed.
INSERT INTO instruments (symbol, name, asset_class, price_decimals, yfinance_symbol, sort_order,
    in_watchlist, feed)
VALUES
    ('GOLD.YAHOO', 'Gold (futures, Yahoo Finance)', 'metal', 2, 'GC=F', 1, false, 'yahoo'),
    ('SILVER.YAHOO', 'Silver (futures, Yahoo Finance)', 'metal', 3, 'SI=F', 2, false, 'yahoo'),
    ('US100.YAHOO', 'Nasdaq 100 (index, Yahoo Finance)', 'index', 1, '^NDX', 5, false, 'yahoo'),
    ('US500.YAHOO', 'S&P 500 (index, Yahoo Finance)', 'index', 1, '^GSPC', 6, false, 'yahoo'),
    ('NZDUSD.YAHOO', 'NZD/USD (Yahoo Finance)', 'fx', 5, 'NZDUSD=X', 18, false, 'yahoo'),
    ('XNGUSD.YAHOO', 'Natural gas (futures, Yahoo Finance)', 'energy', 4, 'NG=F', 19, false,
        'yahoo');
