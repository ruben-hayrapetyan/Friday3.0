-- Your devices in step (25 Dec, change 1): empty, and nothing read of it, until this Friday has a number among them.

-- What it knows of itself among them: its number, their secret, how far it has told and heard (core/among.py).
CREATE TABLE among (
  name TEXT PRIMARY KEY,
  value TEXT NOT NULL
) STRICT;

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
-- its call and its files (commands/lastread.what_it_has); `ours`, whether Friday made it there rather than read it.
CREATE TABLE event_places (
  user_id INTEGER NOT NULL DEFAULT 1,
  item_id INTEGER NOT NULL REFERENCES items (id) ON DELETE CASCADE,
  device INTEGER NOT NULL,
  calendar TEXT,  -- its id in that device's list (kv `calendars_of`)
  event_id TEXT,
  also TEXT NOT NULL DEFAULT '[]',
  has TEXT,
  ours INTEGER NOT NULL DEFAULT 0 CHECK (ours IN (0, 1)),
  PRIMARY KEY (item_id, device)
) STRICT;

-- Which of your devices sends a change to a calendar: the one that has it. NULL: a Friday on its own.
ALTER TABLE event_writes ADD COLUMN device INTEGER;
