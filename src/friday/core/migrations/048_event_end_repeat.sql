-- A repeating event's stop date goes to its calendar too (4 Dec, the user: "update the stop date for calendar into
-- google and mac calendars"): a write that ends the calendar's own repeat on a day, or takes its end away (`rule`:
-- UNTIL=YYYYMMDD, or empty for never). SQLite can't change a CHECK, so the table is made again.
CREATE TABLE event_writes_new (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL DEFAULT 1,
  item_id INTEGER NOT NULL REFERENCES items (id) ON DELETE CASCADE,
  op TEXT NOT NULL CHECK (op IN ('save', 'delete', 'repeat', 'delete_from', 'end_repeat')),
  calendar_id TEXT,  -- for a new event: where it goes
  rule TEXT,  -- for a repeat: its RRULE, like FREQ=WEEKLY;BYDAY=FR; for end_repeat: UNTIL=YYYYMMDD, or empty
  queued_utc TEXT NOT NULL,
  tries INTEGER NOT NULL DEFAULT 0,
  error TEXT,
  done_utc TEXT
) STRICT;
INSERT INTO event_writes_new (id, user_id, item_id, op, calendar_id, rule, queued_utc, tries, error, done_utc)
  SELECT id, user_id, item_id, op, calendar_id, rule, queued_utc, tries, error, done_utc FROM event_writes;
DROP TABLE event_writes;
ALTER TABLE event_writes_new RENAME TO event_writes;
CREATE INDEX event_writes_pending ON event_writes (user_id, done_utc);
