"""24 Dec, the audit: what What gives and Lighten offer does what it says once you press Apply. Dropping a project left
its steps planned and as late as before; lightening today counted hours already gone by; a project's step was offered
the day its project is due; an event partly given to a to-do was offered at the wrong time; a night you'd already moved
the other way was never offered back; and with many locks ahead, the one in a step's way wasn't tried."""

import json
from pathlib import Path

import pytest

from friday.planner.service import replan
from friday.planner.store import current_plan
from tests.commands.helpers import App, new_app

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, horizon_days=14)
    app.do("settings_set", key="daily_cap", value=dict.fromkeys(DAYS, 14))
    return app


def add(app: App, title: str, minutes: int, due: str | None = None, preset: str = "Assignment", **more: object) -> int:
    given = {"title": title, "preset": preset, "duration_min": minutes, **({"due": due} if due else {}), **more}
    return app.do("add", **given)["item"]["id"]


def late(app: App) -> dict[str, float]:
    return {i["title"]: i["hours"] for i in app.do("status")["late_items"]}


def options(app: App, asked: str = "triage", **given: object) -> dict[str, dict]:
    return {o["action"]: o for o in app.do(asked, **given)["options"]}


def apply(app: App, option: dict) -> None:
    for step in option["steps"]:
        app.do(step["command"], **step["input"])
    replan(app.conn, app.now_utc)


# --- dropping a project ---------------------------------------------------------------------------------------------


@pytest.fixture
def thesis(app: App) -> App:
    """A 22-hour report due tomorrow evening that matters most, and a project due before it with two 3-hour steps: more
    than the 24 hours until then."""
    add(app, "Report", 22 * 60, "2026-10-20T18:00", firmness="hard", importance=5)
    project = add(app, "Thesis", 600, "2026-10-20T17:00", preset="Project")
    for step in "AB":
        add(app, f"Step {step}", 180, parent_id=project)
    replan(app.conn, app.now_utc)
    return app


def test_dropping_a_project_drops_its_steps_and_saves_the_hours_it_says(thesis: App) -> None:
    before = sum(late(thesis).values())
    offered = options(thesis)["Drop Thesis"]
    apply(thesis, offered)
    assert sum(late(thesis).values()) == pytest.approx(before - offered["late_hours_saved"], abs=0.25)
    assert {i["status"] for i in thesis.table("items") if i["title"] != "Report"} == {"dropped"}
    planned = {b["title"] for b in thesis.do("plan", start="2026-10-19T00:00", end="2026-10-30T00:00")["blocks"]}
    assert planned == {"Report"}


def test_dropping_a_project_can_be_tried_first(thesis: App) -> None:
    steps = options(thesis)["Drop Thesis"]["steps"]
    given = [{"command": s["command"], "input": s["input"]} for s in steps]
    tried = thesis.do("whatif", changes=given, start="2026-10-19T00:00", end="2026-10-30T00:00")
    assert [c["said"] for c in tried["changes"]] == ["Delete Thesis"]
    assert {b["title"] for b in tried["plan"]["blocks"]} == {"Report"}


def test_a_projects_step_isnt_saved_by_dropping_its_project(app: App) -> None:
    project = add(app, "Thesis", 1500, "2026-10-20T17:00", preset="Project")
    part = add(app, "Results", 1500, "2026-10-20T17:00", parent_id=project, preset="Project")
    add(app, "Write it up", 1500, parent_id=part, importance=5)
    replan(app.conn, app.now_utc)
    assert late(app)
    assert not {"Drop Thesis", "Drop Results"} & set(options(app))


def test_dropping_a_plain_to_do_is_offered_as_before(app: App) -> None:
    add(app, "Report", 22 * 60, "2026-10-20T18:00", firmness="hard", importance=5)
    lab = add(app, "Lab", 360, "2026-10-20T17:00", firmness="hard")
    app.do("pin", id=lab, start="2026-10-19T09:00", end="2026-10-19T15:00", kind="locked")  # in the report's way
    replan(app.conn, app.now_utc)
    offered = options(app)["Drop Lab"]
    assert [s["command"] for s in offered["steps"]] == ["drop"]


# --- lightening a day ------------------------------------------------------------------------------------------------


def day_hours(app: App) -> float:
    return app.do("plan", start="2026-10-19T00:00", end="2026-10-20T04:00")["day_hours"].get("2026-10-19", 0)


@pytest.mark.parametrize("now", ["2026-10-19T09:00", "2026-10-19T14:00", "2026-10-19T17:00", "2026-10-19T22:30"])
def test_lighten_offers_only_the_hours_still_ahead(app: App, now: str) -> None:
    add(app, "Essay", 20 * 60, "2026-10-25T23:00")
    replan(app.conn, app.now_utc)
    app.at(now)
    replan(app.conn, app.now_utc)
    before = day_hours(app)
    offered = [o for a, o in options(app, "lighten", start="2026-10-19", days=1).items() if a.startswith("Start Essay")]
    ahead = 0.0
    for b in app.do("plan", start="2026-10-19T00:00", end="2026-10-20T04:00")["blocks"]:
        lo, hi = max(b["start"][:16], now), b["end"][:16]
        if lo < hi:
            ahead += (int(hi[11:13]) * 60 + int(hi[14:]) + 1440 * (hi[:10] != now[:10])
                      - int(lo[11:13]) * 60 - int(lo[14:]) - 1440 * (lo[:10] != now[:10])) / 60  # fmt: skip
    if ahead < 0.25:
        assert offered == []
        return
    [option] = offered
    assert option["hours_moved"] == pytest.approx(ahead, abs=0.06)
    apply(app, option)
    assert day_hours(app) == pytest.approx(before - option["hours_moved"], abs=0.3)


def test_a_steps_due_is_its_projects_when_lightening(app: App) -> None:
    project = add(app, "Thesis", 180, "2026-10-20T14:00", preset="Project")
    add(app, "Write it up", 180, parent_id=project)
    replan(app.conn, app.now_utc)
    assert options(app, "lighten", start="2026-10-19", days=1) == {}  # due the next day: as a plain to-do isn't


def test_lighten_says_the_due_a_step_has_from_its_project(app: App) -> None:
    project = add(app, "Thesis", 180, "2026-10-23T14:00", preset="Project")
    add(app, "Write it up", 180, parent_id=project)
    replan(app.conn, app.now_utc)
    assert app.do("plan", start="2026-10-19T00:00", end="2026-10-20T04:00")["blocks"], (
        "planned today, so there's something to lighten"
    )
    [option] = options(app, "lighten", start="2026-10-19", days=1).values()
    assert any("Still done by its due" in effect for effect in option["side_effects"])


# --- an event partly given to a to-do --------------------------------------------------------------------------------


def test_an_event_holding_a_to_do_is_offered_at_its_own_time(app: App) -> None:
    add(app, "Report", 30 * 60, "2026-10-20T18:00", firmness="hard")
    doc = add(app, "Design doc", 60, "2026-10-30T17:00")
    poker = app.do("add", title="Poker club", when="fixed", start="2026-10-19T13:00", end="2026-10-19T17:00")
    poker = poker["item"]["id"]
    app.do("event_hold", id=poker, task_id=doc)
    replan(app.conn, app.now_utc)
    said = app.do("triage")
    assert "Skip Poker club (Mon 1pm)" in {o["action"] for o in said["options"]}
    assert [(e["start"][:16], e["end"][:16]) for e in said["events"] if e["title"] == "Poker club"] == [
        ("2026-10-19T13:00", "2026-10-19T17:00")
    ]
    app.at("2026-10-19T13:30")  # begun: neither offers it, though part of it is ahead
    replan(app.conn, app.now_utc)
    said = app.do("triage")
    assert not [o for o in said["options"] if "Poker" in o["action"]]
    assert not [e for e in said["events"] if e["title"] == "Poker club"]


# --- nothing less late (25 Dec) ---------------------------------------------------------------------------------------


def test_what_gives_says_when_no_plan_is_less_late_and_not_of_a_plan_gone_by(app: App) -> None:
    add(app, "Report", 180, "2026-10-19T10:00", firmness="hard")
    replan(app.conn, app.now_utc)
    said = app.do("triage")
    assert said["late"] and said["no_less_late"]
    add(app, "Errand", 30, "2026-10-19T12:00")  # changed since, and not planned again yet
    assert app.do("triage")["no_less_late"] is False


def test_what_gives_says_nothing_of_it_with_nothing_late(app: App) -> None:
    add(app, "Report", 60, "2026-10-23T10:00", firmness="hard")
    replan(app.conn, app.now_utc)
    assert app.do("triage")["no_less_late"] is False


# --- a night moved the other way -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "date, change",
    [("2026-10-20", {}), ("2026-10-20", {"wake": "09:30"}), ("2026-10-19", {"bedtime": "22:30"})],
    ids=["usual nights", "up later tomorrow", "to bed earlier tonight"],
)
def test_an_hour_more_awake_is_offered_from_any_night(app: App, date: str, change: dict) -> None:
    app.do("settings_set", key="daily_cap", value=dict.fromkeys(DAYS, 16))
    add(app, "Big", 20 * 60, "2026-10-20T17:00", firmness="hard", importance=4)
    add(app, "Lab", 8 * 60, "2026-10-20T18:00", firmness="hard", importance=3)
    if change:
        app.do("day_override", date=date, **change)
    replan(app.conn, app.now_utc)
    offered = " ".join(options(app))
    assert "Stay up an hour later tonight" in offered and "Get up an hour earlier tomorrow" in offered


# --- the lock in a step's way ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("own_due", [True, False], ids=["its own due", "its project's"])
def test_the_lock_in_a_steps_way_is_tried_however_many_are_later(app: App, own_due: bool) -> None:
    app.do("settings_set", key="daily_cap", value=dict.fromkeys(DAYS, 16))
    due = "2026-10-20T17:00"
    project = add(app, "Thesis", 1500, due, preset="Project")
    add(app, "Write it up", 1500, due if own_due else None, parent_id=project)
    side = add(app, "Side", 105, "2026-12-01T17:00")
    app.do("pin", id=side, start="2026-10-20T10:00", end="2026-10-20T11:45", kind="locked")
    for n in range(11):  # more than are tried, each longer, all after the due
        later = add(app, f"Later {n}", 120, "2026-12-01T17:00")
        day, hour = 22 + n % 8, 10 + 3 * (n // 8)
        app.do("pin", id=later, start=f"2026-10-{day}T{hour}:00", end=f"2026-10-{day}T{hour + 2}:00", kind="locked")
    app.do("replan")
    conflicts = json.loads(current_plan(app.conn)["report"]).get("conflicts") or []
    assert [c["title"] for c in conflicts] == ["Side"]
