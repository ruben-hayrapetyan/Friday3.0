-- 24 Dec (change 6): Setup wrote down how many searches this computer's cores had room for, so its plans stayed the
-- same, and with it every other default of the engine, where no better one ever reached you. A plan is made with as
-- many everywhere now (engine/sampler.CHAINS). What Setup wrote goes, a key at a time, and with it that number; what
-- was set to something else stays, and all of it where friday.toml says it.
UPDATE settings SET value = (
  SELECT json_group_object(e.key, json(e.value)) FROM (
    SELECT own.key, CASE own.type WHEN 'text' THEN json_quote(own.value) ELSE own.value END AS value
    FROM json_each(settings.value) AS own
    WHERE own.key <> 'chains' AND NOT EXISTS (
      SELECT 1 FROM json_each('{"stage_policy": "lexpolish", "weighted_ratio": 1000.0, "stage_weights": [1000000, 1000, 1], "seed": 0,
  "step_budgets": [{"max_items": 20, "cold": 300000, "warm": 150000}, {"max_items": 60, "cold": 800000, "warm": 300000},
    {"max_items": 150, "cold": 2000000, "warm": 600000}], "warm_t0": 0.01, "t0": 0.1, "t1": 0.003,
  "tabu_after_steps": 2500000, "repair_steps": 400000, "fallback_threshold": 60, "fallback_s": 5.0,
  "fallback_overload_s": 15.0, "fallback_overload_warm_s": 5.0, "fallback_warm_s": 1.0, "fallback_workers": 8,
  "move_weights": {"shift": 1.0, "far_shift": 1.5, "swap": 1.0, "split": 1.0, "merge": 1.0, "transfer": 1.0,
    "grow": 1.0, "shrink": 0.5, "insert": 1.0, "drop": 0.3, "eject": 0.5}, "scale": 100}') AS setups
      WHERE setups.key = own.key AND setups.value = own.value
    )
  ) AS e
)
WHERE key = 'engine' AND NOT EXISTS (
  SELECT 1 FROM kv AS k, json_each(k.value) AS j
  WHERE k.key = 'config_keys' AND k.user_id = settings.user_id AND json_valid(k.value) AND j.value = 'engine'
);
