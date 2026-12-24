-- Prices now come from MetaTrader 5 instead of Capital.com.
ALTER TABLE instruments RENAME COLUMN capital_epic TO broker_symbol;
ALTER TABLE instruments RENAME COLUMN epic_verified_at TO symbol_verified_at;

-- MT5 candles are bid prices plus one spread per candle, so ask = bid + spread.
ALTER TABLE candles
    DROP COLUMN ask_open,
    DROP COLUMN ask_high,
    DROP COLUMN ask_low,
    DROP COLUMN ask_close;
ALTER TABLE candles ADD COLUMN spread double precision;  -- in price units, not points
ALTER TABLE candles ALTER COLUMN source SET DEFAULT 'mt5';

DELETE FROM settings WHERE key = 'capital_environment';
