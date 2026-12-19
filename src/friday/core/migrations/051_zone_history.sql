-- Friday's time zone, and from when (19 Dec, the user: "while the main calendar might be right the insights popups seem
-- to be wrong": a Friday that followed its Mac from New York to Vienna read two months of meals, sleep and work in
-- Vienna's time). What happened is read in the zone it happened in (core/zones.py). The rows from before this are
-- read from the settings changes in the change list: each that set a zone other than the one before, not undone.
CREATE TABLE zones (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL DEFAULT 1,
  from_utc TEXT NOT NULL,
  tz TEXT NOT NULL
) STRICT;
CREATE INDEX zones_by_user ON zones (user_id, from_utc);
INSERT INTO zones (user_id, from_utc, tz)
SELECT user_id, at_utc, tz FROM (
  SELECT user_id, at_utc, tz, lag(tz) OVER (PARTITION BY user_id ORDER BY at_utc, id) AS before FROM (
    SELECT id, user_id, at_utc, json_extract(input, '$.value.timezone') AS tz FROM command_log
    WHERE command = 'settings_set' AND json_extract(input, '$.key') = 'time' AND undone_by IS NULL
      AND json_extract(input, '$.value.timezone') IS NOT NULL
  )
) WHERE before IS NULL OR before != tz;
