"""A day's hours are one number everywhere (23 Nov, the agreement check, web/scripts/agreement-check.mjs: the week's
day header said "0.5 h over" of a day the Plan page's note, the day panel and the month counted at exactly its usual
10 h). The headers counted work over midnight on each side of it (15 Nov), the server all on the day it starts; now the
server counts it on each side too, and every page reads the server's. Monday 19 Oct 2026, 9am."""

from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def test_work_over_midnight_counts_on_each_side_of_it(app: App) -> None:
    essay = app.do("add", title="Essay", duration_min=150)["item"]["id"]
    app.do("pin", id=essay, start="2026-10-19T23:00", kind="locked")
    app.do("replan")
    plan = app.do("plan", start="2026-10-19T00:00", end="2026-10-21T00:00")
    [block] = [b for b in plan["blocks"] if b["item_id"] == essay]
    assert (block["start"], block["end"]) == ("2026-10-19T23:00", "2026-10-20T01:30")
    assert plan["day_hours"]["2026-10-19"] == pytest.approx(1.0)
    assert plan["day_hours"]["2026-10-20"] == pytest.approx(1.5)


# 23 Dec, the audit: a session you missed and Friday planned again counted twice, so the Plan page said "Monday: 6 h
# planned, 3 h past your usual 3 h", with "Lighten that day", of a day holding 3.
@pytest.mark.parametrize("gone", ["missed", "deleted"])
def test_a_session_missed_or_gone_isnt_counted_beside_where_its_planned_now(app: App, gone: str) -> None:
    essay = app.do("add", title="Essay", duration_min=180, due="2026-10-19T23:00")["item"]["id"]
    app.do("pin", id=essay, start="2026-10-19T09:00", end="2026-10-19T12:00", kind="locked")
    app.do("replan")
    app.at("2026-10-19T12:30")
    if gone == "missed":
        app.do("settle", block_key=f"T{essay}@2026-10-19T09:00", status="not_done")
    else:
        app.do("drop", id=essay)
        essay = app.do("add", title="Essay again", duration_min=180, due="2026-10-19T23:00")["item"]["id"]
    app.do("replan")
    plan = app.do("plan", start="2026-10-19T00:00", end="2026-10-21T00:00")
    states = {b["state"] for b in plan["blocks"] if b["end"] <= "2026-10-19T12:30"}
    assert states == {"missed" if gone == "missed" else "gone"}
    assert plan["day_hours"]["2026-10-19"] == pytest.approx(3.0)
