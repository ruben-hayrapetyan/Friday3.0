-- Your devices in step (25 Dec, change 1): empty, and nothing read of it, until this Friday has a number among them.

-- What it knows of itself among them: its number, their secret, how far it has told and heard (core/among.py).
CREATE TABLE among (
  name TEXT PRIMARY KEY,
  value TEXT NOT NULL
) STRICT;
INSERT INTO among (name, value) VALUES ('own', '"' || lower(hex(randomblob(16))) || '"');

-- The last number this device gave a row of each table (core/numbers.py): one of a row that's gone isn't given again.
-- Beside them, the last moment and the last place given in `in_step`, and one number for all of it (its digest).
CREATE TABLE numbered (
  tbl TEXT PRIMARY KEY,
  last INTEGER NOT NULL
) STRICT;

-- What each part of each row is, when that was said and on which device (devices/changes.py). More than one line of a
-- part: said apart, on devices that hadn't heard of each other's; the latest stands. `seen`: the latest it replaced, by
-- device. `arrived`: in which order they came here, for what's still to send.
CREATE TABLE in_step (
  tbl TEXT NOT NULL,
  key TEXT NOT NULL,
  part TEXT NOT NULL,
  at_ms INTEGER NOT NULL,
  device INTEGER NOT NULL,
  said TEXT,  -- NULL: not there any more
  seen TEXT NOT NULL,
  arrived INTEGER NOT NULL,
  apart INTEGER NOT NULL DEFAULT 0 CHECK (apart IN (0, 1)),  -- one of several, and they differ
  PRIMARY KEY (tbl, key, part, at_ms, device)
) STRICT;
CREATE INDEX in_step_arrived ON in_step (arrived);
CREATE INDEX in_step_latest ON in_step (at_ms, device);
CREATE INDEX in_step_apart ON in_step (tbl, key, part) WHERE apart = 1;
CREATE INDEX in_step_once ON in_step (tbl, said) WHERE part = 'once';

-- Rows written since what they are was last looked at; filled by triggers (devices/changes.py) once devices are joined.
CREATE TABLE touched (
  tbl TEXT NOT NULL,
  key TEXT NOT NULL,
  PRIMARY KEY (tbl, key)
) STRICT;

-- Which calendar each event is on, said by the device that has that calendar, for those that can't see it
-- (commands/places.py). What it has there: `event_id`; `also`, the other calendars it's on, by id; `has`, its guests,
-- its call and its files (commands/lastread.what_it_has); `ours`, whether Friday made it there rather than read it;
-- `found_utc`, when that device last took it from there or put it there.
CREATE TABLE event_places (
  user_id INTEGER NOT NULL DEFAULT 1,
  item_id INTEGER NOT NULL REFERENCES items (id) ON DELETE CASCADE,
  device INTEGER NOT NULL,
  calendar TEXT,  -- its id in that device's list (kv `calendars_of`); NULL once it's gone from it
  event_id TEXT,  -- the event there, or the one that's gone
  also TEXT NOT NULL DEFAULT '[]',
  has TEXT,
  ours INTEGER NOT NULL DEFAULT 0 CHECK (ours IN (0, 1)),
  found_utc TEXT,
  PRIMARY KEY (item_id, device)
) STRICT;

-- What waits in the Inbox of the device that read it, as another shows and answers it (commands/cards.py): a row of
-- `suggestions`, and `origin`, what it was read from as its card shows it and what accepting it takes.
CREATE TABLE cards (
  id INTEGER PRIMARY KEY,  -- the suggestion's
  user_id INTEGER NOT NULL DEFAULT 1,
  device INTEGER NOT NULL,
  batch TEXT,
  command TEXT NOT NULL,
  input TEXT NOT NULL,
  quotes TEXT NOT NULL DEFAULT '{}',
  confidence REAL NOT NULL DEFAULT 1.0,
  duplicate_of INTEGER REFERENCES items (id) ON DELETE SET NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'rejected', 'superseded')),
  created_utc TEXT NOT NULL,
  decided_utc TEXT,
  item_id INTEGER REFERENCES items (id) ON DELETE SET NULL,
  origin TEXT NOT NULL
) STRICT;

-- Which of your devices sends a change to a calendar: the one that has it. NULL: a Friday on its own.
ALTER TABLE event_writes ADD COLUMN device INTEGER;
-- The event a move deleted from the calendar it was on, by its id there; NULL: it's that one still, on another
ALTER TABLE event_writes ADD COLUMN took TEXT;

-- Where one event is, and what's said of it, is asked for one event at a time as another device's changes come in
CREATE INDEX suggestions_by_item ON suggestions (item_id);
CREATE INDEX suggestions_by_copy ON suggestions (duplicate_of);
CREATE INDEX event_writes_by_item ON event_writes (item_id);
