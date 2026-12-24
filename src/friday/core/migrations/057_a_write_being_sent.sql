-- 24 Dec, the audit: a change to a calendar undone while it was being sent went through all the same, and nothing told
-- the calendar otherwise. `taken_utc`: being sent since then, by Friday or by the Mac app; empty once it's known how
-- that went. And a number is never given twice (AUTOINCREMENT): the one just taken back had its number given to the
-- next, which the answer for the first then marked as made. SQLite can't add that, so the table is made again, as 050 did.
CREATE TABLE event_writes_new (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL DEFAULT 1,
  item_id INTEGER NOT NULL REFERENCES items (id) ON DELETE CASCADE,
  op TEXT NOT NULL CHECK (op IN ('save', 'delete', 'repeat', 'delete_from', 'end_repeat', 'move')),
  calendar_id TEXT,  -- for a new event: where it goes; for a move: where to ("" for only in Friday)
  rule TEXT,  -- for a repeat: its RRULE, like FREQ=WEEKLY;BYDAY=FR; for end_repeat: UNTIL=YYYYMMDD, or empty; for a save: what it sent
  queued_utc TEXT NOT NULL,
  tries INTEGER NOT NULL DEFAULT 0,
  error TEXT,
  done_utc TEXT,
  taken_utc TEXT
) STRICT;
INSERT INTO event_writes_new (id, user_id, item_id, op, calendar_id, rule, queued_utc, tries, error, done_utc)
  SELECT id, user_id, item_id, op, calendar_id, rule, queued_utc, tries, error, done_utc FROM event_writes;
DROP TABLE event_writes;
ALTER TABLE event_writes_new RENAME TO event_writes;
CREATE INDEX event_writes_pending ON event_writes (user_id, done_utc);
