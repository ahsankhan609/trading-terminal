-- One comment for a story that several websites tell, and reports that go on after a restart.

ALTER TABLE news
    ADD COLUMN comment_of bigint REFERENCES news (id) ON DELETE SET NULL; -- whose comment it got

CREATE INDEX news_same_story ON news (comment_of) WHERE comment_of IS NOT NULL;

CREATE TABLE ai_waiting (
    topic text PRIMARY KEY, -- "report", or what is explained, such as "position/088691"
    title text NOT NULL,
    symbols text[] NOT NULL DEFAULT '{}', -- of a macro report
    asked_at timestamptz NOT NULL DEFAULT now()
);
