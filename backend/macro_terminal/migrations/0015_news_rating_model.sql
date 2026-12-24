-- Which model rated an item, because there is now a second one. Before this there was only Jev.
ALTER TABLE news ADD COLUMN rating_model text;
UPDATE news SET rating_model = 'jev-1.13-free' WHERE rated_at IS NOT NULL;
