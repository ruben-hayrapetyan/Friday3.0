"""How many searches a plan is made with, side by side (change 6, 24 Dec): the same on every computer, so the same week
gets the same plan on all of them, and a computer with fewer cores only takes longer. It was the cores less one (C90):
11 on one Mac, 3 on another, 1 on GitHub's, which missed Priya's lunch where no Mac would. Setup wrote that computer's
number, and every other default of the engine with it, into your settings, where a better default never reached them."""

import json
from pathlib import Path

import pytest

import friday.engine.sampler as sampler
from friday.core.settings import DEFAULTS
from friday.planner.build import scheduler_config
from friday.planner.service import replan
from friday.planner.store import load_settings
from tests.commands.helpers import new_app
from tests.engine.helpers import at, item, problem


@pytest.mark.parametrize("cores", [1, 2, 4, 12])
def test_as_many_on_every_computer_and_never_more_at_once_than_leaves_one_core_free(
    monkeypatch: pytest.MonkeyPatch, cores: int
) -> None:
    monkeypatch.setattr(sampler, "performance_cores", lambda: cores)
    made = scheduler_config(DEFAULTS).sampler
    assert made.chains == sampler.CHAINS
    assert made.threads == min(sampler.CHAINS, max(1, cores - 1))


@pytest.mark.parametrize("warm", [False, True])
def test_the_same_week_gets_the_same_plan_with_one_core_three_or_eight(warm: bool) -> None:
    from dataclasses import replace

    from friday.engine.scheduler import schedule

    def planned(threads: int) -> dict[str, tuple[int, ...]]:
        work = [item("assignment", n, duration_units=4 + n % 5, due_utc=at(n % 3, "20:00")) for n in range(1, 13)]
        config = scheduler_config(DEFAULTS, threads=threads)
        week = problem(work, ["late_work", "late_tasks", "late_night"], slots=192)
        return schedule(week, replace(config, use_fallback=False), warm=warm).plan

    assert planned(1) == planned(3) == planned(8)


@pytest.mark.parametrize("name", ["overload-100", "chains-103", "broken-104", "sittings-102", "tight-102"])
def test_nor_do_the_cores_decide_a_week_that_can_not_all_fit(name: str) -> None:
    # where several starts are repaired side by side, and a search ends once nothing could be less late
    from dataclasses import replace

    from friday.engine.scheduler import StepBudget, schedule
    from tests.bench.yardstick import weeks

    made = dict(weeks([int(name.split("-")[1])]))[name]

    def planned(threads: int) -> tuple[dict[str, tuple[int, ...]], tuple[int, ...]]:
        config = scheduler_config(DEFAULTS, threads=threads)
        few = (StepBudget(10**6, 15_000, 15_000),)
        result = schedule(made(), replace(config, use_fallback=False, step_budgets=few, repair_steps=20_000))
        return result.plan, tuple(result.evaluation.stage_values)

    alone = planned(1)
    assert planned(3) == alone
    assert planned(8) == alone


def test_a_number_in_your_settings_still_wins(tmp_path: Path) -> None:
    app = new_app(tmp_path)  # its engine settings say 2
    assert scheduler_config(load_settings(app.conn)).sampler.chains == 2


def test_a_plan_says_how_many_it_was_made_with(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    app.do("settings_set", key="engine", value={"chains": None})
    app.do("add", title="Essay", preset="Assignment", due="2026-10-22T23:59", duration_min=120)
    replan(app.conn, app.now_utc)
    report = app.conn.execute("SELECT report FROM plans WHERE status = 'current'").fetchone()[0]
    assert f'"chains": {sampler.CHAINS},' in report


# What Setup wrote (core/migrations/060_the_engines_own.sql)

SETUPS = json.loads("""{"stage_policy": "lexpolish", "weighted_ratio": 1000.0, "stage_weights": [1000000, 1000,
  1], "seed": 0, "step_budgets": [{"max_items": 20, "cold": 300000, "warm": 150000},
  {"max_items": 60, "cold": 800000, "warm": 300000}, {"max_items": 150, "cold": 2000000,
  "warm": 600000}], "warm_t0": 0.01, "t0": 0.1, "t1": 0.003, "tabu_after_steps": 2500000,
  "repair_steps": 400000, "fallback_threshold": 60, "fallback_s": 5.0,
  "fallback_overload_s": 15.0, "fallback_overload_warm_s": 5.0, "fallback_warm_s": 1.0,
  "fallback_workers": 8, "move_weights": {"shift": 1.0, "far_shift": 1.5, "swap": 1.0,
  "split": 1.0, "merge": 1.0, "transfer": 1.0, "grow": 1.0, "shrink": 0.5, "insert": 1.0,
  "drop": 0.3, "eject": 0.5}, "scale": 100}""")
BUDGETS = [{"max_items": 20, "cold": 1000, "warm": 500}]


@pytest.mark.parametrize(
    ("saved", "in_the_file", "after"),
    [
        (SETUPS | {"chains": 11}, False, {}),  # Setup's own: the engine's defaults are followed again
        ({k: v for k, v in SETUPS.items() if k != "fallback_overload_warm_s"} | {"chains": 3}, False, {}),  # an older's
        # what you set stays, and that computer's number goes
        (SETUPS | {"chains": 11, "seed": 7, "step_budgets": BUDGETS}, False, {"seed": 7, "step_budgets": BUDGETS}),
        (SETUPS | {"chains": 11, "stage_policy": "strict"}, False, {"stage_policy": "strict"}),
        (SETUPS | {"chains": 6}, True, SETUPS | {"chains": 6}),  # friday.toml says it: yours
    ],
)
def test_the_number_setup_wrote_down_goes_and_what_you_set_stays(
    tmp_path: Path, saved: dict, in_the_file: bool, after: dict
) -> None:
    from friday.core import db

    app = new_app(tmp_path)
    app.conn.execute("DELETE FROM settings WHERE key = 'engine'")
    app.conn.execute("INSERT INTO settings (key, value, version, updated_utc) VALUES ('engine', ?, 1, '2026-10-22')",
                     [json.dumps(saved)])  # fmt: skip
    app.conn.execute("INSERT OR REPLACE INTO kv (key, value) VALUES ('config_keys', ?)",
                     [json.dumps(["engine"] if in_the_file else ["rules"])])  # fmt: skip
    script = next(Path(db.__file__).parent.glob("migrations/*_the_engines_own.sql")).read_text()
    app.conn.executescript(script)
    row = app.conn.execute("SELECT value FROM settings WHERE key = 'engine'").fetchone()
    assert json.loads(row[0]) == after
    engine = load_settings(app.conn)["engine"]
    assert engine.chains == after.get("chains") and engine.seed == after.get("seed", 0)
    assert engine.repair_steps == after.get("repair_steps", DEFAULTS["engine"].repair_steps)


def test_setup_writes_no_engine_settings(tmp_path: Path) -> None:
    from friday.core.db import connect
    from friday.server.main import initialize

    path = tmp_path / "friday.db"
    initialize(path, "America/New_York", "23:30", "07:30", 0)
    conn = connect(path)
    assert conn.execute("SELECT count(*) FROM settings WHERE key = 'engine'").fetchone()[0] == 0
    conn.close()
