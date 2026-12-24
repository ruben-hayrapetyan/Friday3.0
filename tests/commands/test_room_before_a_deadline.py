"""Work Friday isn't sure of is planned to end early enough for a slow one (24 Dec, change 7: the user approved "Yes,
plan it early enough for a slow one"): the most likely length is planned, and the rest of its range is left before a
hard deadline, never by making something else late. Whole system, Monday 19 Oct 2026, 9am."""

from pathlib import Path
from typing import Any

import pytest

from friday.core.time import parse_local, to_utc
from friday.planner.service import replan
from tests.commands.helpers import TZ, App, new_app
from tests.commands.test_project_pace import planned


def at(local: str) -> int:
    return to_utc(parse_local(local), TZ)


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)
    rules = [r for r in app.do("settings")["rules"] if r["type"] != "finish_early"]  # nothing else asks for early
    app.do("settings_set", key="rules", value=rules)
    return app


def ends(app: App, id: int) -> int:
    return max(end for item, _, end in planned(app) if item == id)


def lab(app: App, **more: Any) -> dict[str, Any]:
    given = {"title": "Lab 6", "preset": "Assignment", "due": "2026-10-19T17:00", "firmness": "hard"} | more
    return app.do("add", **given)["item"]


def essay(app: App, **more: Any) -> int:
    """Three hours of your own, due at the same time."""
    given = {
        "title": "Essay",
        "preset": "Assignment",
        "due": "2026-10-19T17:00",
        "firmness": "hard",
        "duration_min": 180,
    }
    return app.do("add", **(given | more))["item"]["id"]


def test_an_unsure_one_comes_before_one_whose_length_you_know(app: App) -> None:
    other, unsure = essay(app), lab(app)
    replan(app.conn, app.now_utc)
    least, most = unsure["estimate"]["range"]
    assert most - unsure["duration_min"] >= 180, "nothing timed yet: far from sure"
    assert ends(app, unsure["id"]) + most - unsure["duration_min"] <= at("2026-10-19T17:00")
    assert ends(app, other) <= at("2026-10-19T17:00")


def test_its_room_makes_nothing_late(app: App) -> None:
    """Something due sooner, hard or soft, still comes first."""
    for firmness in ("hard", "soft"):
        first = essay(app, title=f"Reading {firmness}", due="2026-10-19T12:30", firmness=firmness, duration_min=90)
        unsure = lab(app, title=f"Lab {firmness}")
        replan(app.conn, app.now_utc)
        assert ends(app, first) <= at("2026-10-19T12:30") and ends(app, unsure["id"]) <= at("2026-10-19T17:00")
        app.do("drop", id=first)
        app.do("drop", id=unsure["id"])


def test_why_says_it(app: App) -> None:
    unsure = lab(app)
    replan(app.conn, app.now_utc)
    block = next(b for b in app.do("plan")["blocks"] if b["item_id"] == unsure["id"])
    said = app.do("why", key=block["key"])["sentence"]
    assert "Planned to be done by" in said and "it could take" in said, said
