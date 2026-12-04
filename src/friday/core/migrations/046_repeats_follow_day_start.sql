-- A repeat's window opens at your day start, but one made before you changed it stayed at the old one: 4am for every
-- day start set before 4 Dec (a tester's weekly to-dos ended "Sun 4am", not "end of day"). The move needs each
-- repeat's times in your timezone, so it is left to the next materialize (commands/series.follow_day_start_repeats),
-- which the jobs run at once when this is set. A day start of 4am has nothing to move.
INSERT OR REPLACE INTO kv (user_id, key, value)
SELECT user_id, 'repeats_day_start_from', '"04:00"' FROM settings
WHERE key = 'time' AND json_valid(value) AND coalesce(json_extract(value, '$.day_start'), '04:00') != '04:00';
