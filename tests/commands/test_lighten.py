"""Lightening a week that holds more than your usual (15 Nov: a client's Load ahead said a week held 1 h more than
they could do, and its button opened what gives when work is late, which said everything fits)."""

from datetime import datetime
from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, horizon_days=14)
    # about lightening a week, not late nights: the after-midnight price off (9 Dec: with it, "Earlier wins" moved the
    # essay's half hours after the weekend's midnight, before its 12:30am bedtime, into the evenings, the side project
    # left the week for the next, and there was nothing to lighten; tests/commands/test_late_after_midnight.py)
    rules = app.do("settings")["rules"]
    off = [r | {"params": r["params"] | {"midnight": False}} if r["type"] == "late_night" else r for r in rules]
    app.do("settings_set", key="rules", value=off)
    app.do("add", title="Essay", duration_min=20 * 60, due="2026-10-25T23:00", firmness="hard")
    app.do("add", title="Side project", duration_min=5 * 60)
    app.do("add", title="Lab report", duration_min=2 * 60, due="2026-10-26T12:00", firmness="hard")
    app.do("replan")
    return app


def test_flexible_work_in_the_week_is_offered_to_start_after_it_and_applying_it_lightens_the_week(app: App) -> None:
    before = app.do("load", weeks=2)[0]["hours"]
    options = app.do("lighten", start="2026-10-19")["options"]
    # the essay is due that week and the lab report the morning after: neither can leave it on time
    assert [o["action"] for o in options] == ["Start Side project on Mon 26"]
    (side,) = options
    assert 0 < side["hours_moved"] <= 5
    assert side["side_effects"] == ["Most of it goes to the week of Mon 26"]
    assert side["steps"] == [{"command": "edit", "input": {"id": 2, "release": "2026-10-26T04:00"}}]
    for step in side["steps"]:
        app.do(step["command"], **step["input"])
    app.do("replan")
    after = app.do("load", weeks=2)
    assert after[0]["hours"] == pytest.approx(before - side["hours_moved"], abs=0.5)
    assert after[1]["hours"] >= side["hours_moved"] - 0.5
    assert app.do("status")["late_items"] == []


def test_a_day_is_lightened_to_the_days_after_it(app: App) -> None:
    # Monday holds some of the essay, due Sunday: it can start Tuesday and still be done in time
    monday = app.do("plan", start="2026-10-19T00:00", end="2026-10-20T04:00")["blocks"]
    minutes = [
        (datetime.fromisoformat(b["end"]) - datetime.fromisoformat(b["start"])).total_seconds() / 60
        for b in monday
        if b["title"] == "Essay"
    ]
    (essay,) = app.do("lighten", start="2026-10-19", days=1)["options"]
    assert minutes and (essay["action"], essay["hours_moved"]) == ("Start Essay on Tue 20", sum(minutes) / 60)
    goes, due = essay["side_effects"]
    assert goes.startswith("Most of it goes to ") and due == "Still done by its due, Sun 25"


def test_days_past_what_friday_plans_have_nothing_to_offer(app: App) -> None:
    assert app.do("lighten", start="2027-06-07")["options"] == []
