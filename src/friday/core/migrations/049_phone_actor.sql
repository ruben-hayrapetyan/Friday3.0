-- Your iPhone's changes are its own (C145, 9 Dec): the Mac app's link to the phone sends what you do there as actor
-- `phone`, which may run only what registry.PHONE_COMMANDS lists and undo only what it did. SQLite can't change a
-- CHECK, so the log is rebuilt as in 003; ids are kept, so `undone_by` still points where it did.
CREATE TABLE command_log_new (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL DEFAULT 1,
  at_utc TEXT NOT NULL,
  actor TEXT NOT NULL CHECK (actor IN ('you', 'cli', 'job', 'config', 'phone') OR actor LIKE 'agent:%'
                             OR actor LIKE 'sync:%' OR actor LIKE 'mcp:%'),
  command TEXT NOT NULL,
  input TEXT NOT NULL,
  result TEXT NOT NULL,
  undo TEXT,
  idempotency_key TEXT UNIQUE,
  undone_by INTEGER REFERENCES command_log (id)
) STRICT;
INSERT INTO command_log_new SELECT * FROM command_log;
DROP TABLE command_log;
ALTER TABLE command_log_new RENAME TO command_log;
