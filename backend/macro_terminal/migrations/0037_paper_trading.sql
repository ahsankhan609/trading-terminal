-- Signals of the technical strategies, and accounts that trade them on paper. Nothing here is ever
-- sent to a broker.

-- What the strategies look at, apart from the watchlist. "rate" is only for accounts in other
-- currencies. A night costs this part of the price (below zero: it pays), read at IC Markets on
-- 30 December 2026. The smallest trade is read from MetaTrader 5 when it is connected.
CREATE TABLE trade_markets (
    id            smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    symbol        text NOT NULL UNIQUE,
    broker_symbol text NOT NULL UNIQUE,
    name          text NOT NULL,
    kind          text NOT NULL CHECK (kind IN ('share', 'index', 'metal', 'energy', 'rate')),
    decimals      smallint NOT NULL,
    night_buy     double precision NOT NULL,
    night_sell    double precision NOT NULL,
    unit_step     double precision NOT NULL CHECK (unit_step > 0)
);

INSERT INTO trade_markets
    (symbol, broker_symbol, name, kind, decimals, night_buy, night_sell, unit_step) VALUES
    ('US100', 'USTEC', 'Nasdaq 100', 'index', 1, 0.00027848, 0.00002421, 0.1),
    ('US500', 'US500', 'S&P 500', 'index', 1, 0.00027884, 0.00002422, 0.1),
    ('GOLD', 'XAUUSD', 'Gold', 'metal', 2, 0.00014719, -0.00009714, 1),
    ('SILVER', 'XAGUSD', 'Silver', 'metal', 3, 0.00014734, -0.00009661, 50),
    ('WTI', 'XTIUSD', 'WTI crude oil', 'energy', 3, -0.00006084, 0.00032702, 1),
    ('BRENT', 'XBRUSD', 'Brent crude oil', 'energy', 3, -0.00058576, 0.00111410, 1),
    ('AAPL', 'AAPL.NAS-24', 'Apple', 'share', 3, 0.00016611, -0.00002722, 1),
    ('ABT', 'ABT.NYSE-24', 'Abbott', 'share', 3, 0.00016611, -0.00002722, 1),
    ('AMD', 'AMD.NAS-24', 'AMD', 'share', 3, 0.00016611, -0.00002722, 1),
    ('AMZN', 'AMZN.NAS-24', 'Amazon', 'share', 3, 0.00016611, -0.00002722, 1),
    ('AXP', 'AXP.NYSE-24', 'American Express', 'share', 4, 0.00016611, -0.00002722, 1),
    ('BABA', 'BABA.NYSE-24', 'Alibaba', 'share', 2, 0.00016611, -0.00002722, 1),
    ('C', 'C.NYSE-24', 'Citigroup', 'share', 3, 0.00016611, -0.00002722, 1),
    ('COP', 'COP.NYSE-24', 'ConocoPhillips', 'share', 3, 0.00016611, -0.00002722, 1),
    ('CRM', 'CRM.NYSE-24', 'Salesforce', 'share', 3, 0.00016611, -0.00002722, 1),
    ('CVX', 'CVX.NYSE-24', 'Chevron', 'share', 2, 0.00016611, -0.00002722, 1),
    ('DIS', 'DIS.NYSE-24', 'Walt Disney', 'share', 2, 0.00016611, -0.00002722, 1),
    ('GE', 'GE.NYSE-24', 'GE Aerospace', 'share', 3, 0.00016611, -0.00002722, 1),
    ('GOOG', 'GOOG.NAS-24', 'Alphabet', 'share', 2, 0.00016611, -0.00002722, 1),
    ('HD', 'HD.NYSE-24', 'Home Depot', 'share', 2, 0.00016611, -0.00002722, 1),
    ('JNJ', 'JNJ.NYSE-24', 'Johnson & Johnson', 'share', 2, 0.00016611, -0.00002722, 1),
    ('JPM', 'JPM.NYSE-24', 'JPMorgan Chase', 'share', 2, 0.00016611, -0.00002722, 1),
    ('KMB', 'KMB.NAS-24', 'Kimberly-Clark', 'share', 3, 0.00016611, -0.00002722, 1),
    ('MA', 'MA.NYSE-24', 'Mastercard', 'share', 2, 0.00016611, -0.00002722, 1),
    ('MRK', 'MRK.NYSE-24', 'Merck', 'share', 4, 0.00016611, -0.00002722, 1),
    ('MS', 'MS.NYSE-24', 'Morgan Stanley', 'share', 3, 0.00016611, -0.00002722, 1),
    ('MSFT', 'MSFT.NAS-24', 'Microsoft', 'share', 2, 0.00016611, -0.00002722, 1),
    ('NEM', 'NEM.NYSE-24', 'Newmont', 'share', 3, 0.00016611, -0.00002722, 1),
    ('NOW', 'NOW.NYSE-24', 'ServiceNow', 'share', 3, 0.00016611, -0.00002722, 1),
    ('NVDA', 'NVDA.NAS-24', 'NVIDIA', 'share', 2, 0.00016611, -0.00002722, 1),
    ('ORCL', 'ORCL.NYSE-24', 'Oracle', 'share', 2, 0.00016611, -0.00002722, 1),
    ('PEP', 'PEP.NAS-24', 'PepsiCo', 'share', 3, 0.00016611, -0.00002722, 1),
    ('PG', 'PG.NYSE-24', 'Procter & Gamble', 'share', 2, 0.00016611, -0.00002722, 1),
    ('PLTR', 'PLTR.NAS-24', 'Palantir', 'share', 3, 0.00016611, -0.00002722, 1),
    ('SPCX', 'SPCX.NAS-24', 'SpaceX', 'share', 3, 0.00016611, -0.00002722, 1),
    ('TSLA', 'TSLA.NAS-24', 'Tesla', 'share', 2, 0.00016611, -0.00002722, 1),
    ('UNH', 'UNH.NYSE-24', 'UnitedHealth', 'share', 3, 0.00016611, -0.00002722, 1),
    ('UPS', 'UPS.NYSE-24', 'UPS', 'share', 3, 0.00016611, -0.00002722, 1),
    ('V', 'V.NYSE-24', 'Visa', 'share', 2, 0.00016611, -0.00002722, 1),
    ('WMT', 'WMT.NAS-24', 'Walmart', 'share', 2, 0.00016611, -0.00002722, 1),
    ('XOM', 'XOM.NYSE-24', 'Exxon Mobil', 'share', 2, 0.00016611, -0.00002722, 1),
    ('EURUSD', 'EURUSD', 'EUR / USD', 'rate', 5, 0.00000000, 0.00000000, 1),
    ('GBPUSD', 'GBPUSD', 'GBP / USD', 'rate', 5, 0.00000000, 0.00000000, 1),
    ('AUDUSD', 'AUDUSD', 'AUD / USD', 'rate', 5, 0.00000000, 0.00000000, 1),
    ('NZDUSD', 'NZDUSD', 'NZD / USD', 'rate', 5, 0.00000000, 0.00000000, 1),
    ('USDCHF', 'USDCHF', 'USD / CHF', 'rate', 5, 0.00000000, 0.00000000, 1),
    ('USDCAD', 'USDCAD', 'USD / CAD', 'rate', 5, 0.00000000, 0.00000000, 1),
    ('USDJPY', 'USDJPY', 'USD / JPY', 'rate', 3, 0.00000000, 0.00000000, 1);

-- Finished 5-minute candles. They never change again, so that a signal can always be explained.
CREATE TABLE trade_candles (
    market_id smallint NOT NULL REFERENCES trade_markets (id),
    ts        timestamptz NOT NULL,
    open      double precision NOT NULL,
    high      double precision NOT NULL,
    low       double precision NOT NULL,
    close     double precision NOT NULL,
    spread    double precision,
    PRIMARY KEY (market_id, ts)
) WITH (
    tsdb.hypertable,
    tsdb.partition_column = 'ts',
    tsdb.chunk_interval = '1 month',
    tsdb.create_default_indexes = false,
    tsdb.segmentby = 'market_id',
    tsdb.orderby = 'ts DESC'
);
CALL remove_columnstore_policy('trade_candles', if_exists => true);
CALL add_columnstore_policy('trade_candles', after => INTERVAL '3 months');

CREATE TABLE signals (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    strategy   text NOT NULL,
    market_id  smallint NOT NULL REFERENCES trade_markets (id),
    day        date NOT NULL,                 -- in New York
    number     smallint NOT NULL,             -- 1 or 2: the first or second entry of the day
    side       smallint NOT NULL CHECK (side IN (1, -1)),
    at         timestamptz NOT NULL,          -- when the candle closed outside the box
    seen_at    timestamptz NOT NULL DEFAULT now(),
    late       boolean NOT NULL,              -- found too late to be traded
    entry      double precision NOT NULL,
    stop       double precision NOT NULL,
    target     double precision NOT NULL,
    box_high   double precision NOT NULL,
    box_low    double precision NOT NULL,
    spread     double precision NOT NULL,
    checked    timestamptz NOT NULL,          -- all candles before this were looked at
    moved_at   timestamptz,                   -- when the stop went to the entry
    closed_at  timestamptz,
    exit       double precision,
    result     text CHECK (result IN ('win', 'loss', 'even', 'void')),
    r          double precision,              -- in risks, after the spread
    UNIQUE (strategy, market_id, day, number),
    CHECK ((closed_at IS NULL) = (result IS NULL))
);
CREATE INDEX signals_newest ON signals (at DESC, id DESC);
CREATE INDEX signals_open ON signals (market_id) WHERE closed_at IS NULL;

CREATE TABLE paper_accounts (
    id              integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name            text NOT NULL UNIQUE,
    notes           text NOT NULL DEFAULT '',
    currency        text NOT NULL,
    start_balance   double precision NOT NULL CHECK (start_balance > 0),
    strategies      text[] NOT NULL,
    risk            double precision NOT NULL,  -- of the balance, for each trade
    most_risk       double precision NOT NULL,  -- of the balance, for all open trades together
    commission      text NOT NULL CHECK (commission IN ('order', 'unit', 'percent')),
    commission_buy  double precision NOT NULL CHECK (commission_buy >= 0),
    commission_sell double precision NOT NULL CHECK (commission_sell >= 0),
    slippage        double precision NOT NULL,  -- part of the spread, at the entry and at a stop
    nights          boolean NOT NULL,           -- whether nights cost something
    created_at      timestamptz NOT NULL DEFAULT now()
);
INSERT INTO paper_accounts (name, currency, start_balance, strategies, risk, most_risk, commission,
    commission_buy, commission_sell, slippage, nights)
VALUES ('playground', 'USD', 100000, '{orb}', 0.0025, 0.05, 'order', 1, 1, 0, true);

-- One row for each signal and account, also when it was not traded.
CREATE TABLE paper_trades (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id    integer NOT NULL REFERENCES paper_accounts (id) ON DELETE CASCADE,
    signal_id     bigint NOT NULL REFERENCES signals (id),
    state         text NOT NULL CHECK (state IN ('open', 'closed', 'skipped', 'missed')),
    reason        text NOT NULL DEFAULT '',   -- why it was not traded
    units         double precision,
    price         double precision,           -- paid, with the slippage
    rate          double precision,           -- what a dollar was worth in the account's currency
    risked        double precision,           -- in the account's currency, like all below
    commission    double precision,
    nights        double precision,
    closed_at     timestamptz,
    exit          double precision,
    profit        double precision,           -- after all costs
    balance       double precision,           -- of the account, after it
    UNIQUE (account_id, signal_id),
    CHECK ((state = 'closed') = (profit IS NOT NULL))
);
CREATE INDEX paper_trades_open ON paper_trades (account_id) WHERE state = 'open';
