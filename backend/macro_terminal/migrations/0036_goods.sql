-- Predictions of gold and silver, and of oil and natural gas. They learn from the older history,
-- and are made and judged on the prices of IC Markets.
ALTER TABLE study_series DROP CONSTRAINT study_series_kind_check;
ALTER TABLE study_series ADD CONSTRAINT study_series_kind_check
    CHECK (kind IN ('share', 'index', 'factor', 'home', 'metals', 'energy'));
ALTER TABLE study_series DROP CONSTRAINT study_series_origin_check;
ALTER TABLE study_series ADD CONSTRAINT study_series_origin_check
    CHECK (origin IN ('yahoo', 'riksbank', 'ecb', 'bank_of_canada', 'stoxx', 'icmarkets'));
ALTER TABLE study_versions DROP CONSTRAINT study_versions_kind_check;
ALTER TABLE study_versions ADD CONSTRAINT study_versions_kind_check
    CHECK (kind IN ('share', 'index', 'metals', 'energy'));
