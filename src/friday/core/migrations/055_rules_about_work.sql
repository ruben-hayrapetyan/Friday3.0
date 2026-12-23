-- Rules in your words saved before are put as they're read now (audit, 23 Dec), from the reading kept with each:
-- "No work on Saturdays" isn't about meals and routines (at Always it left Saturday without lunch and dinner): a rule
--   for work names all kinds but Routine, as the built-in rules do; it had no scope, which is everything.
-- "Gym right after class" follows your classes: it looked for events called "class", which none was.
-- "Groceries on Sunday afternoons" is for then: only Sunday's other hours were avoided, so Monday was as good.
-- Other rules stay as they are, in their order.
UPDATE settings SET version = version + 1, value = (
  SELECT json_group_array(json(CASE
    WHEN read.kind = 'after' AND json_extract(read.rule, '$.params.events.title') IN ('class', 'classes')
      THEN json_set(read.scoped, '$.params.events', json('{"event_kind": "class"}'))
    WHEN read.kind = 'window' AND read.rel = 'between' AND read.days > 0
      AND read.subject NOT IN ('work', 'deep work', 'light work', 'undated work')
      THEN json_set(read.scoped, '$.params.other_days', json('true'))
    ELSE read.scoped END))
  FROM (
    SELECT said.*, CASE
      WHEN coalesce(json_type(said.rule, '$.scope'), 'null') = 'null' AND said.subject = 'work'
        AND said.kind IN ('window', 'days', 'free', 'cap', 'early', 'after', 'night_before')
      THEN json_set(said.rule, '$.scope', json('{"except_preset": ["Routine"]}'))
      ELSE said.rule END AS scoped
    FROM (
      SELECT r.value AS rule,
        json_extract(k.value, '$."' || json_extract(r.value, '$.name') || '".reading.kind') AS kind,
        json_extract(k.value, '$."' || json_extract(r.value, '$.name') || '".reading.subject') AS subject,
        json_extract(k.value, '$."' || json_extract(r.value, '$.name') || '".reading.rel') AS rel,
        json_array_length(k.value, '$."' || json_extract(r.value, '$.name') || '".reading.days') AS days
      FROM json_each(settings.value) AS r
      LEFT JOIN kv AS k ON k.user_id = settings.user_id AND k.key = 'rule_readings'
      ORDER BY r.key
    ) AS said
  ) AS read
)
WHERE key = 'rules' AND json_valid(value) AND json_type(value) = 'array'
  AND EXISTS (SELECT 1 FROM kv WHERE kv.user_id = settings.user_id AND kv.key = 'rule_readings');
