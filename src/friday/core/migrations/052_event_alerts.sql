-- An event's alert, set on the event as Apple's Calendar has it (21 Dec, approved: UI/goals-4-2/notifications.html):
-- minutes before it starts, 0 at its start; NULL, no alert. Events read from your calendars bring theirs; one you
-- make starts at 10 minutes before (an all-day one, the day before at 9am).
ALTER TABLE items ADD COLUMN alert_min INTEGER;
