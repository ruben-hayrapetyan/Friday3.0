"""A rule for work the plan has none of says "Covers nothing in this plan", not "Kept throughout this plan" (30 Nov:
the user's exam prep rule, misread to hold only prep named "actual exam date", said it was kept while it held
nothing, and the Math 1920 prep it was meant for went early)."""

from pathlib import Path

import pytest

from friday.planner.service import replan
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)  # Monday 19 October, 09:00
    app.do("add", text="problem set ~2h due thu 23:59")
    return app


def rule(app: App, name: str) -> dict:
    return next(r for r in app.do("rules") if r["name"] == name)


def test_a_rule_for_work_there_is_none_of_covers_nothing(app: App) -> None:
    app.do("rule_add", text="prep for the chemistry quiz as close to the quiz as possible")
    replan(app.conn, app.now_utc)
    (mine,) = [r for r in app.do("rules") if r["name"].startswith("you:")]
    assert mine["effect"] == "Covers nothing in this plan"
    assert mine["kept"] == "" and mine["violated"] == []  # no "kept 7 of 7 days" beside it either


def test_once_there_is_such_work_it_is_kept_or_violated_again(app: App) -> None:
    app.do("rule_add", text="readings as late as possible")
    replan(app.conn, app.now_utc)
    name = next(r["name"] for r in app.do("rules") if r["name"].startswith("you:"))
    assert rule(app, name)["effect"] == "Covers nothing in this plan"
    app.do("add", text="reading ch 4 ~1h due fri 23:59")
    replan(app.conn, app.now_utc)
    assert rule(app, name)["effect"].startswith(("Kept throughout", "Violated"))


def test_a_rule_for_everything_is_never_said_to_cover_nothing(app: App) -> None:
    app.do("rule_add", text="no work after 11pm")
    replan(app.conn, app.now_utc)
    for r in app.do("rules"):
        if r["enabled"] and r["name"] in ("you:no-work-after-11pm", "late_night", "even_load"):
            assert r["effect"] != "Covers nothing in this plan", r["name"]


def test_switched_off_it_is_off(app: App) -> None:
    app.do("rule_add", text="readings as late as possible")
    name = next(r["name"] for r in app.do("rules") if r["name"].startswith("you:"))
    app.do("rule_set", name=name, enabled=False)
    replan(app.conn, app.now_utc)
    assert rule(app, name)["effect"] == "Off"


def test_a_plan_where_every_rule_is_kept_says_kept_not_off(tmp_path: Path) -> None:
    """30 Nov: with nothing costing anything on any day, every rule on said "Off"."""
    app = new_app(tmp_path)
    app.do("add", text="problem set ~1h due fri 23:59")
    app.do("rule_add", text="no work after 11pm")
    replan(app.conn, app.now_utc)
    mine = rule(app, "you:no-work-after-11pm")
    assert mine["enabled"] and mine["effect"].startswith(("Kept throughout", "Violated"))


def test_before_any_plan_it_says_nothing_yet(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    app.do("rule_add", text="no work after 11pm")
    assert rule(app, "you:no-work-after-11pm")["effect"] == ""
