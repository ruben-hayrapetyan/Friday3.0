-- "None" is an AI choice now, and what a new Friday starts with (24 Dec, the user's answer): nothing is sent to an AI
-- until you choose one. Before, Claude was read with unless you chose another, and a Friday that did so never wrote it
-- down: with the new start alone, everyone who read with the Claude Code on their computer would have lost it at the
-- update. So a Friday already set up (its time or sleep is kept, which `fridayd init` and Setup both save) keeps
-- Claude, written down now. A new one has no settings yet when this runs, so it starts with none.
INSERT INTO settings (user_id, key, value, version, updated_utc)
SELECT user_id, 'llm', '{"provider": "claude"}', max(version), max(updated_utc)
FROM settings
WHERE key IN ('time', 'sleep')
  AND NOT EXISTS (SELECT 1 FROM settings AS had WHERE had.user_id = settings.user_id AND had.key = 'llm')
GROUP BY user_id;
-- One saved without saying which AI meant Claude too.
UPDATE settings SET value = json_set(value, '$.provider', 'claude')
WHERE key = 'llm' AND json_valid(value) AND json_type(value) = 'object' AND json_type(value, '$.provider') IS NULL;
