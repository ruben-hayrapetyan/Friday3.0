-- 24 Dec (change 7): how much work an assignment's instructions say it is ({"size": {"problems": 9, "pages": 14}}),
-- counted on this computer, with where Canvas keeps them and when to ask for them again (commands/sizes.py). Never the
-- instructions themselves.
ALTER TABLE raw_inputs ADD COLUMN counted TEXT;
CREATE INDEX raw_inputs_counted ON raw_inputs (source_id) WHERE counted IS NOT NULL;
