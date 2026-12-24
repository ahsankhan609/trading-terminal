-- Instruments can now be added from everything the broker offers, not only the first 15.
ALTER TABLE instruments
    DROP CONSTRAINT instruments_asset_class_check,
    ADD CONSTRAINT instruments_asset_class_check CHECK (
        asset_class IN ('metal', 'energy', 'index', 'fx', 'rate', 'stock', 'fund', 'other')
    ),
    -- Removing an instrument only hides it: its candles stay, and adding it again continues them.
    ADD COLUMN in_watchlist boolean NOT NULL DEFAULT true;
