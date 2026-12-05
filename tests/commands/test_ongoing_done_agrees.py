"""An ongoing project's week says the time done that the plan counts (5 Dec, the suite's random world 15: the plan
counted three hours of Practice done, its past blocks not yet reviewed, and planned no more; the ongoing view said 0
done, and the week looked forgotten). Past blocks count as done until a review says otherwise (§8 rule 1), on the card
as in the plan: the plan saves what it counted (`goal_done_min`) and the card reads it. Whole system through the
commands and replans, Monday 9 Nov 2026."""

import json
from pathlib import Path

import pytest

from friday.core.time import parse_utc
from friday.planner.service import replan
from tests.commands.helpers import App, new_app
from tests.commands.test_ongoing_projects import MONDAY, guitar


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now=MONDAY, horizon_days=14)


def card(app: App, series: int) -> dict:
    return next(o for o in app.do("ongoing_projects") if o["id"] == series)["week"]


def guitar_blocks(app: App, item_id: int) -> list[tuple[int, int]]:
    plan = app.table("plans")[-1]["id"]
    return sorted((parse_utc(b["start_utc"]), parse_utc(b["end_utc"])) for b in app.table("blocks")
                  if b["plan_id"] == plan and b["item_id"] == item_id)  # fmt: skip


def test_its_planned_time_once_past_counts_as_done_on_the_card(app: App) -> None:
    series = guitar(app, hours=4)
    replan(app.conn, app.now_utc)
    week = card(app, series)
    assert (week["done_min"], week["planned_min"]) == (0, 240)
    start, end = guitar_blocks(app, week["item_id"])[0]
    app.now_utc = end + 5  # the first sitting over, not reviewed
    replan(app.conn, app.now_utc)
    week = card(app, series)
    report = json.loads(app.table("plans")[-1]["report"])
    assert week["done_min"] == end - start == report["goal_done_min"][str(week["item_id"])]  # was 0
    assert week["done_min"] + week["planned_min"] >= 240  # the rest still planned (a goal may plan up to its cap)


def test_what_you_recorded_counts_as_before(app: App) -> None:
    series = guitar(app, hours=4)
    item = card(app, series)["item_id"]
    app.do("log", id=item, start="2026-11-09T07:30", end="2026-11-09T08:30")  # this morning, before now
    replan(app.conn, app.now_utc)
    week = card(app, series)
    assert week["done_min"] == 60 and week["done_min"] + week["planned_min"] >= 240
