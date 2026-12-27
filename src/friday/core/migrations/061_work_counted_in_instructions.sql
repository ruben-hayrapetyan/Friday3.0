-- 24 Dec (change 7): how much work an assignment's instructions say it is ({"size": {"problems": 9, "pages": 14}}),
-- counted on this computer, with where Canvas keeps them and when to ask for them again (commands/sizes.py). Never the
-- instructions themselves.
ALTER TABLE raw_inputs ADD COLUMN counted TEXT;
CREATE INDEX raw_inputs_counted ON raw_inputs (source_id) WHERE counted IS NOT NULL;

-- A calendar link's events were kept with their descriptions, instructions too. A link's next reading leaves those out
-- (ingest/ics.py without_description); one switched off isn't read again, and nothing else needs its events' text.
UPDATE raw_inputs SET content = '' WHERE (content LIKE '%DESCRIPTION%' OR content LIKE '%X-ALT-DESC%')
  AND source_id IN (SELECT id FROM sources WHERE kind = 'ics' AND enabled = 0);
