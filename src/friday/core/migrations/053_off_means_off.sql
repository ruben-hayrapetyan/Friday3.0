-- Off means off (21 Dec, the user: "when i do show for my 'family' calendars, it didn't show"): a calendar hidden and
-- switched off had a Show button that could show nothing, its events put away. Such a calendar leaves Show now, kept
-- as hidden in its config, so switching it back on hides it again (commands/calendars.py leave_show, back_on_show).
-- One still read, or hidden with a namesake still read, keeps its button.
UPDATE sources SET config = json_set(config, '$.hidden', json('true'))
WHERE kind IN ('gcal', 'mac', 'ics') AND enabled = 0
  AND name IN (
    SELECT t.value FROM settings s, json_each(s.value, '$.toolbar') t
    WHERE s.key = 'calendar_look' AND s.user_id = sources.user_id
  )
  AND NOT EXISTS (
    SELECT 1 FROM sources o
    WHERE o.user_id = sources.user_id AND o.name = sources.name AND o.enabled = 1 AND o.kind IN ('gcal', 'mac', 'ics')
  );

UPDATE settings SET
  value = json_set(value, '$.toolbar', json((
    SELECT json_group_array(t.value) FROM json_each(settings.value, '$.toolbar') t
    WHERE t.value NOT IN (
      SELECT name FROM sources
      WHERE user_id = settings.user_id AND enabled = 0 AND kind IN ('gcal', 'mac', 'ics')
        AND json_extract(config, '$.hidden') = 1
    )
  ))),
  version = version + 1
WHERE key = 'calendar_look' AND EXISTS (
  SELECT 1 FROM json_each(settings.value, '$.toolbar') t
  WHERE t.value IN (
    SELECT name FROM sources
    WHERE user_id = settings.user_id AND enabled = 0 AND kind IN ('gcal', 'mac', 'ics')
      AND json_extract(config, '$.hidden') = 1
  )
);
