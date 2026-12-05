-- A repeating event's stop date (4 Dec, the user: "add functionality for making a repeat have a stop date"). Friday's
-- own repeats say it in their rule (UNTIL or COUNT); a calendar's repeat keeps its rule as the calendar has it, and
-- Friday's stop date beside it (`ends_on`, a local date: no time of it after that day comes in). `ended_items`: the
-- times a stop date took, kept dropped so a later date (or none) brings back these and not the ones you dropped.
ALTER TABLE series ADD COLUMN ends_on TEXT;
ALTER TABLE series ADD COLUMN ended_items TEXT NOT NULL DEFAULT '[]';
