-- An event moved to another calendar (11 Dec, the user: "there is no way to easily change the clanedar of an event in
-- friday"): a write that takes it from the calendar it's on to `calendar_id` (another calendar's id, or "" for only
-- in Friday). SQLite can't change a CHECK, so the table is made again, as 048 did.
CREATE TABLE event_writes_new (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL DEFAULT 1,
  item_id INTEGER NOT NULL REFERENCES items (id) ON DELETE CASCADE,
  op TEXT NOT NULL CHECK (op IN ('save', 'delete', 'repeat', 'delete_from', 'end_repeat', 'move')),
  calendar_id TEXT,  -- for a new event: where it goes; for a move: where to ("" for only in Friday)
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
