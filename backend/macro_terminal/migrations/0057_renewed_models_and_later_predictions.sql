-- Missed days are filled later, by the models that were in use then and from the prices until that close only.
ALTER TABLE study_moments ADD COLUMN later boolean NOT NULL DEFAULT false;
COMMENT ON COLUMN study_moments.later IS 'made after the next session had begun, as the models would have said it in time. It counts';
COMMENT ON TABLE study_missed IS 'days without a prediction, until it is made later. Those without a price stay';

-- New models learn every month, and are compared with those in use on days that neither had seen.
ALTER TABLE study_versions ADD COLUMN used_at timestamptz;
ALTER TABLE study_versions ADD COLUMN refused_at timestamptz;
ALTER TABLE study_versions ADD COLUMN proof jsonb;
COMMENT ON COLUMN study_versions.used_at IS 'since when it predicts. Only of the live ones. NULL: on trial, or refused';
COMMENT ON COLUMN study_versions.proof IS 'how it did on the days since it learned, as in study_renewal.py';
UPDATE study_versions SET used_at = learned_at WHERE live;
