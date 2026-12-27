"""Try elsewhere and Why name what a block costs by your rules (23 Dec, the audit: moving an undated to-do said
"minimize changes undated +1.0", the name of a part the planner builds beside your rule). A part counts as its rule;
a price of the planner's own, with no rule on the Rules page, says what it's for."""

from pathlib import Path

import pytest

from friday.commands.explain import by_rule
from friday.planner.build import build_problem
from friday.planner.prepare import build_input
from friday.planner.snapshot import take_snapshot
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


RULES = {"minimize_changes", "late_night", "keep_meals", "spread"}


def test_a_part_the_planner_builds_counts_as_its_rule_and_the_numbers_add_up() -> None:
    costs = {
        "minimize_changes": 200,
        "minimize_changes_undated": 100,
        "late_night": 50,
        "late_night:past_bed": 400,
        "late_night:after_midnight": -30,
        "keep_meals:travel": 7,
        "spread": -1,
    }
    folded = by_rule(costs, RULES)
    assert folded == {"minimize_changes": 300, "late_night": 420, "keep_meals": 7, "spread": -1}
    assert sum(folded.values()) == sum(costs.values())


def test_a_rule_of_yours_that_only_looks_like_a_part_stays_itself() -> None:
    mine = {"read_undated", "read", "nap:travel"}
    assert by_rule(dict.fromkeys(mine, 1), mine) == dict.fromkeys(mine, 1)
    assert by_rule({"gym_undated": 5}, {"spread"}) == {"gym_undated": 5}  # no such rule: nothing to count it as


def test_the_planners_own_prices_are_in_words() -> None:
    made = {
        "pin_hold": 1,
        "meal_window": 2,
        "project_pace": 3,
        "room_to_run_over": 6,
        "break_days:School+Lab": 4,
        "break_days:X": 5,
    }
    own = by_rule(made, RULES)
    assert all("_" not in name and ":" not in name and name[0].isupper() for name in own)
    assert sorted(own.values()) == [1, 2, 3, 6, 9]  # two breaks' tags are one line


def test_moving_an_undated_task_costs_by_the_rule_you_know(app: App) -> None:
    app.do("add", title="Sort photos", duration_min=60)
    app.do("replan")
    (block, *_) = app.do("plan")["blocks"]
    answer = app.do("why_not", key=block["key"], start="2026-10-21T14:00")
    assert answer["difference"].get("minimize_changes"), answer  # what its new place costs, by its rule's name
    assert not [n for n in answer["difference"] if n.endswith("_undated")]
    assert sum(answer["difference"].values()) == answer["total"]


def test_every_price_the_planner_can_ask_is_a_rule_or_words(app: App) -> None:
    """With a pin, a meal rule, a project's pace and a break on, so each part the planner builds is there."""
    app.do("vacation_add", name="Fall break", start="2026-10-21", end="2026-10-23", mode="light")
    app.do("add", title="Essay", duration_min=60)
    problem = build_problem(build_input(take_snapshot(app.conn, app.now_utc)))
    rules = {r["name"] for r in app.do("settings")["rules"]}
    made = {r.name for r in problem.rules}
    assert {"pin_hold", "meal_window", "minimize_changes_undated", "late_night:past_bed"} <= made
    unsaid = [n for n in by_rule(dict.fromkeys(made, 1), rules) if n not in rules and ("_" in n or ":" in n)]
    assert unsaid == []


def test_why_adds_a_rules_parts_up_and_says_it_once(app: App) -> None:
    app.do("add", title="Sort photos", duration_min=60)
    app.do("replan")
    (block, *_) = app.do("plan")["blocks"]
    app.conn.execute(
        "UPDATE blocks SET cost = ?", ['{"minimize_changes": 100, "minimize_changes_undated": 200, "pin_hold": 250}']
    )
    said = app.do("why", key=block["key"])
    assert said["costs"]["minimize_changes"] == 300 and said["total"] == 550
    assert "undated" not in said["sentence"] and "pin hold" not in said["sentence"]
    assert "3.0 for" in said["sentence"] and "2.5 for" in said["sentence"]
