"""What the "won't make it" window offers, after a tester's notes (30 Nov): "I clicked 'get up an hour earlier' about
4-5 times ... The task is 2 hours long so this only should have shown up twice, maximum", and on a break "another
option should be to exceed the 'soft limit' of work time that day". Your answers: an hour earlier (or later to bed) at
a time, never more hours in all than the late work is long, never on a break day; on a break day, "Work an hour more
on Wed", again as often as it helps."""

from pathlib import Path

import pytest

from friday.planner.service import replan
from tests.commands.helpers import App, new_app

MON, TUE, WED, THU = "2026-10-19", "2026-10-20", "2026-10-21", "2026-10-22"


def offered(app: App) -> dict[str, dict]:
    replan(app.conn, app.now_utc)
    return {o["action"]: o for o in app.do("triage")["options"]}


def take(app: App, option: dict) -> None:
    for step in option["steps"]:
        app.do(step["command"], **step["input"])


def earlier(options: dict[str, dict]) -> list[str]:
    return [a for a in options if a.startswith("Get up an hour earlier")]


@pytest.fixture
def app(tmp_path: Path) -> App:
    """Monday 11:20pm; a 2-hour report due Tuesday noon, a lecture from 8:30 until then (sleep 11:30pm-7:30am, then
    the morning's routine): only an earlier morning has room for it."""
    app = new_app(tmp_path, now=f"{MON}T23:20")
    app.do("add", title="lecture", when="fixed", start=f"{TUE}T08:30", end=f"{TUE}T12:00")
    app.do("add", title="report", due=f"{TUE}T12:00", duration_min=120, firmness="hard")
    return app


def test_an_hour_earlier_is_offered_no_more_times_than_the_work_is_hours_long(app: App) -> None:
    taken = 0
    for _ in range(4):
        options = earlier(offered(app))
        if not options:
            break
        take(app, offered(app)[options[0]])
        taken += 1
    assert 1 <= taken <= 2  # the report is 2 hours: at most two hours earlier in all


def test_no_earlier_morning_or_later_night_on_a_break(app: App) -> None:
    app.do("vacation_add", name="Break", start=MON, end=WED, mode="light")
    options = offered(app)
    assert not earlier(options) and not [a for a in options if a.startswith("Stay up an hour later")]


@pytest.fixture
def on_break(tmp_path: Path) -> App:
    """Tuesday morning, on a Light break to Thursday, 1 hour a day; 6 hours of essay due Thursday night."""
    app = new_app(tmp_path, now=f"{TUE}T09:00")
    app.do("vacation_add", name="Break", start=TUE, end=THU, mode="light", work_min=60)
    app.do("add", title="essay", due=f"{THU}T23:00", duration_min=360, firmness="hard")
    return app


def more(options: dict[str, dict]) -> list[str]:
    return [a for a in options if a.startswith("Work an hour more on ")]


def test_a_break_day_offers_an_hour_more_and_again(on_break: App) -> None:
    options = offered(on_break)
    found = more(options)
    assert found, list(options)
    first = options[found[0]]
    assert first["action"].endswith("(2 h instead of 1 h)")
    take(on_break, first)
    again = more(offered(on_break))
    assert again and any("(3 h instead of 2 h)" in a or "(2 h instead of 1 h)" in a for a in again)


def test_an_hour_more_is_never_past_your_usual_day(on_break: App) -> None:
    for _ in range(12):
        options = offered(on_break)
        found = more(options)
        if not found:
            break
        take(on_break, options[found[0]])
    caps = {r["date"]: r.get("cap_hours") for r in on_break.table("day_overrides")}
    assert all(v is None or v <= 8 for v in caps.values())


# Events you've worked through or skipped before, first (your answer: "Ones you skip or work through"), and what the
# window needs for "Pick an event to work through…" and "Leave it late".


@pytest.fixture
def busy(tmp_path: Path) -> App:
    """Monday 9am; 6 hours of report due at 4pm; a club meeting 10am-12pm and a study group 1pm-3pm in the way."""
    app = new_app(tmp_path, now=f"{MON}T09:00")
    app.do("add", title="report", due=f"{MON}T16:00", duration_min=360, firmness="hard")
    for title, start, end in (("Club meeting", "10:00", "12:00"), ("Study group", "13:00", "15:00")):
        app.do("add", title=title, when="fixed", start=f"{MON}T{start}", end=f"{MON}T{end}")
    return app


def past(app: App, title: str) -> int:
    """The same event last week."""
    return app.do("add", title=title, when="fixed", start="2026-10-12T10:00", end="2026-10-12T12:00")["item"]["id"]


def test_an_event_you_worked_through_before_is_offered_to_work_through(tmp_path: Path) -> None:
    """3 hours of report due at noon, the club meeting 10am-noon the only thing in the way."""
    busy = new_app(tmp_path, now=f"{MON}T09:00")
    busy.do("add", title="report", due=f"{MON}T12:00", duration_min=180, firmness="hard")
    busy.do("add", title="Club meeting", when="fixed", start=f"{MON}T10:00", end=f"{MON}T12:00")
    busy.do("event_choice", id=past(busy, "Club meeting"), choice="through")
    options = offered(busy)
    found = [a for a in options if a.startswith("Work through Club meeting")]
    assert found, list(options)
    option = options[found[0]]
    assert option["steps"][0]["command"] == "event_choice" and option["steps"][0]["input"]["choice"] == "through"
    assert "You've worked through it before" in option["side_effects"]


def test_an_event_you_skipped_before_is_offered_saying_so(busy: App) -> None:
    gone = past(busy, "Study group")
    busy.conn.execute("UPDATE items SET status = 'skipped' WHERE id = ?", [gone])
    options = offered(busy)
    found = [a for a in options if a.startswith("Skip Study group")]
    assert found and "You've skipped it before" in options[found[0]]["side_effects"]


def test_the_window_knows_the_late_work_and_the_events_before_its_due(busy: App) -> None:
    replan(busy.conn, busy.now_utc)
    out = busy.do("triage")
    report = next(i["id"] for i in busy.table("items") if i["title"] == "report")
    assert out["late_ids"] == [report]
    assert [e["title"] for e in out["events"]] == ["Club meeting", "Study group"]
