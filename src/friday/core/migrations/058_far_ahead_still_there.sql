-- 24 Dec, the audit: an event made in Friday for past the weeks a calendar is read was taken for gone from it at the
-- next reading, and never looked at again: deleted there later, it stayed here for good. The events still to come that
-- were set aside that way are read again as any other: gone from the calendar once their week is read, they go. One
-- Friday asked or decided to take out (it has a drop) was looked at, and stays as it is.
UPDATE raw_inputs SET status = 'extracted' WHERE status = 'ignored'
  AND source_id IN (SELECT id FROM sources WHERE kind IN ('gcal', 'mac'))
  AND NOT EXISTS (SELECT 1 FROM suggestions d WHERE d.raw_input_id = raw_inputs.id AND d.command = 'drop')
  AND EXISTS (
    SELECT 1 FROM suggestions s JOIN items i ON i.id = s.item_id
    WHERE s.raw_input_id = raw_inputs.id AND s.status = 'accepted' AND i.status = 'todo'
      AND i.start_utc > strftime('%Y-%m-%dT%H:%MZ', 'now')
  );
