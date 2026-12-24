-- The comparison is done: IC Markets has fewer gaps and the right times, so its version of each
-- instrument takes over the name and the place in the watchlist. No candle changes.
-- IC Markets has nothing before 20 March 2023. The MetaQuotes candles stay for the years before,
-- out of sight and in rows of their own, such as GOLD.MQ.
CREATE TEMPORARY TABLE pair ON COMMIT DROP AS
SELECT new.id AS new_id, old.id AS old_id, old.symbol, old.aliases, old.in_watchlist
FROM instruments new JOIN instruments old ON old.id = new.candidate_for;

UPDATE instruments i SET symbol = i.symbol || '.MQ', name = i.name || ' (older history, MetaQuotes)',
    aliases = '{}', in_watchlist = false
FROM pair WHERE i.id = pair.old_id;

UPDATE instruments i SET symbol = pair.symbol, aliases = pair.aliases,
    in_watchlist = pair.in_watchlist
FROM pair WHERE i.id = pair.new_id;

ALTER TABLE instruments DROP COLUMN candidate_for;
