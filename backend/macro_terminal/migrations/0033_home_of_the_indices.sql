-- What moves an index at home: its market, yields, currency and more, from Yahoo and from the
-- central banks and exchanges that publish them.
ALTER TABLE study_series DROP CONSTRAINT study_series_kind_check;
ALTER TABLE study_series ADD CHECK (kind IN ('share', 'index', 'factor', 'home'));
ALTER TABLE study_series ADD COLUMN origin text NOT NULL DEFAULT 'yahoo'
    CHECK (origin IN ('yahoo', 'riksbank', 'ecb', 'bank_of_canada', 'stoxx'));
COMMENT ON COLUMN study_series.yahoo_symbol IS 'its name at the origin';
COMMENT ON COLUMN study_series.yahoo_at IS 'when the origin was read last';

ALTER TABLE study_prices DROP CONSTRAINT study_prices_source_check;
ALTER TABLE study_prices ADD CHECK (source IN ('yahoo', 'icmarkets', 'official'));
COMMENT ON COLUMN study_prices.source IS
    'official: one number a day, in open, high, low and close. Never mixed in one calculation';

-- The first models looked at American data for all indices. The tests of the past years are made
-- again with the new ones. Live predictions stay for ever.
CREATE TEMPORARY TABLE old_tests ON COMMIT DROP AS
    SELECT id FROM study_versions WHERE kind = 'index' AND NOT live;
CREATE TEMPORARY TABLE old_moments ON COMMIT DROP AS
    SELECT id FROM study_moments WHERE version_id IN (SELECT id FROM old_tests);
DELETE FROM study_notes WHERE moment_id IN (SELECT id FROM old_moments);
DELETE FROM study_results WHERE moment_id IN (SELECT id FROM old_moments);
DELETE FROM study_predictions WHERE moment_id IN (SELECT id FROM old_moments);
DELETE FROM study_moments WHERE id IN (SELECT id FROM old_moments);
DELETE FROM study_versions WHERE id IN (SELECT id FROM old_tests);
DELETE FROM study_test_days WHERE kind = 'index';
DELETE FROM study_test_chances WHERE kind = 'index';
