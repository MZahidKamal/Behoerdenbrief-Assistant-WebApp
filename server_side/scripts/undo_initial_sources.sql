-- ONLY FOR A LOCAL DATABASE, NEVER FOR PRODUCTION.
-- Undo the last run of `seed_initial_data` for the knowledge sources (T-193).
--
-- Only after the developer said yes, and only while no worker runs. Run it as one
-- transaction that stops at the first error:
-- `psql --single-transaction --set ON_ERROR_STOP=1`. Run it once: a second time, it
-- would undo the run of the seed before the last one.
--
-- The seed writes everything in one transaction, so all its rows have the same
-- `created_at`. That is how this file finds them:
-- - a source that existed before has only a record of the seed, so it stays;
-- - the records of an older run stay;
-- - authorities and plans stay, and the next seed finds them again.
--
-- The chunks go with their source. The rows in `token_usages` stay without a source,
-- as when an admin deletes one: the money is spent.

DELETE FROM knowledge_sources AS source
USING seed_records AS record
WHERE record.row_id = source.id
  AND record.seed_key LIKE 'source:%'
  AND record.created_at = source.created_at
  AND record.created_at = (SELECT max(created_at) FROM seed_records);

DELETE FROM application_settings
WHERE setting_key = 'recrawl_interval_days'
  AND created_at = (SELECT max(created_at) FROM seed_records);

DELETE FROM seed_records
WHERE created_at = (SELECT max(created_at) FROM seed_records);
