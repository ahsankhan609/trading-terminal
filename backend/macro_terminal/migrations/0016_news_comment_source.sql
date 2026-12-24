-- What the model had read when it wrote a comment.
ALTER TABLE news ADD COLUMN comment_source text
    CHECK (comment_source IN ('article', 'summary', 'headline'));

-- Until now it was given only the headline and the start of the text.
UPDATE news SET comment_source =
    CASE WHEN length(coalesce(body, '')) < 200 THEN 'headline' ELSE 'summary' END
    WHERE comment IS NOT NULL;

-- They are written again where the article can be read. Links of Google News cannot be opened.
UPDATE news SET commented_at = NULL
    WHERE comment IS NOT NULL AND url NOT LIKE 'https://news.google.com/%';
