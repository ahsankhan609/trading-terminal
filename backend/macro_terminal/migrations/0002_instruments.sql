-- 13 tradable instruments plus 2 references. Capital.com epics stay empty until
-- Phase 1 verifies them against GET /markets.
INSERT INTO instruments
    (symbol, name, asset_class, is_reference, price_decimals, yfinance_symbol, aliases, sort_order)
VALUES
    ('GOLD',   'Gold',             'metal',  false, 2, 'GC=F',      '{XAU,XAUUSD}',     1),
    ('SILVER', 'Silver',           'metal',  false, 3, 'SI=F',      '{XAG,XAGUSD}',     2),
    ('BRENT',  'Brent crude oil',  'energy', false, 2, 'BZ=F',      '{UKOIL}',          3),
    ('WTI',    'WTI crude oil',    'energy', false, 2, 'CL=F',      '{USOIL}',          4),
    ('US100',  'US Tech 100',      'index',  false, 1, '^NDX',      '{NAS100,NDX}',     5),
    ('US500',  'US 500',           'index',  false, 1, '^GSPC',     '{SPX,SPX500}',     6),
    ('EURUSD', 'Euro / US dollar', 'fx',     false, 5, 'EURUSD=X',  '{EUR}',            7),
    ('GBPUSD', 'Pound / US dollar', 'fx',    false, 5, 'GBPUSD=X',  '{GBP,CABLE}',      8),
    ('USDCHF', 'US dollar / Swiss franc', 'fx', false, 5, 'USDCHF=X', '{CHF}',          9),
    ('USDJPY', 'US dollar / Yen',  'fx',     false, 3, 'USDJPY=X',  '{JPY}',           10),
    ('EURJPY', 'Euro / Yen',       'fx',     false, 3, 'EURJPY=X',  '{}',              11),
    ('GBPJPY', 'Pound / Yen',      'fx',     false, 3, 'GBPJPY=X',  '{}',              12),
    ('CHFJPY', 'Swiss franc / Yen', 'fx',    false, 3, 'CHFJPY=X',  '{}',              13),
    ('DXY',    'US dollar index',  'index',  true,  3, 'DX-Y.NYB',  '{USDX}',          14),
    ('US10Y',  'US 10-year yield', 'rate',   true,  3, '^TNX',      '{TNX}',           15);
