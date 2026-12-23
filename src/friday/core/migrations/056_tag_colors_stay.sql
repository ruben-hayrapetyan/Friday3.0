-- A tag keeps its color when others come and go (audit, 23 Dec: one with none of its own wore one of Chroma's paints
-- by its place in the alphabet, so adding "Art" changed CS 2110's and MATH 2940's). A new tag is dealt its color when
-- it's made (core/paints.next_paint); those from before get the one they show now.
UPDATE areas SET color = (
  SELECT CASE (SELECT count(*) FROM areas AS b WHERE b.user_id = areas.user_id AND b.name < areas.name) % 9
    WHEN 0 THEN 'blue' WHEN 1 THEN 'orange' WHEN 2 THEN 'green' WHEN 3 THEN 'violet' WHEN 4 THEN 'yellow'
    WHEN 5 THEN 'pink' WHEN 6 THEN 'sapgreen' WHEN 7 THEN 'purple' ELSE 'graphite' END
)
WHERE color IS NULL OR color = '';
