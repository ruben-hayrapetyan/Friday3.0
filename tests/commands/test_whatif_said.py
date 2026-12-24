"""What if, each kind of change said in words (a skip, a pin, a shove, a day's limits, an add that can't be made),
a change that makes work less late, and routines left out of when work ends."""

from datetime import date
from pathlib import Path

import pytest

from friday.commands import whatif
from friday.planner.service import replan
from tests.commands.helpers import App, new_app
from tests.commands.test_combined_edges import timed
from tests.commands.test_whatif import busy, coffee, essay_day, tried


@pytest.fixture
def app(tmp_path: Path) -> App:  # Monday 2026-10-19, 9am
    whatif.BEFORE.clear()
    return new_app(tmp_path)


def test_each_kind_of_change_is_said_in_words(app: App) -> None:
    essay = essay_day(app)
    lab = next(i["id"] for i in app.table("items") if i["title"] == "Lab")
    out = tried(
        app,
        ("edit", {"id": essay, "title": "Essay draft"}),
        ("pin", {"id": essay, "start": "2026-10-19T14:00"}),
        ("unpin", {"id": essay}),
        ("skip", {"id": lab}),
        ("shove", {"range": "30m"}),
        ("day_override", {"date": "2026-10-20", "cap_hours": 4}),
        ("repeat", {"id": essay, "every": "mon"}),
    )
    assert [c["said"] for c in out["changes"]] == [
        "Change Essay draft",
        "Plan Essay draft at Mon 2pm",
        "Let Friday place Essay draft",
        "Skip Lab, Mon 9am",
        "Keep today 9–9:30am free",  # 23 Dec, the audit: said as "Keep 30m free", "Keep 14:00-17:00 +0d free" and
        "Change Tuesday's limits",  # "Change 2026-10-20's limits", beside "Mon 2pm" everywhere else in the list
        "Make Essay draft repeat every Monday",
    ]


def test_a_pin_with_no_time_and_a_skip_of_something_unknown_say_what_they_can(app: App) -> None:
    out = tried(app, ("skip", {"id": 99999}), ("add", {"text": ""}))
    skipped, added = out["changes"]
    assert skipped["said"] == "Skip it" and skipped["error"]
    assert added["said"] == "Add an item" and added["error"]
    assert out["said"] == "Nothing to try yet"


def test_a_list_of_ids_from_earlier_changes_is_resolved(app: App) -> None:
    assert whatif.resolved({"ids": [whatif.placeholder(0, 0), 7]}, [[41]]) == {"ids": [41, 7]}


def test_taking_away_what_made_work_late_says_it_is_less_late(app: App) -> None:
    essay_day(app)
    app.do("add", title="Coffee", when="fixed", start="2026-10-19T14:00", end="2026-10-19T17:00")
    replan(app.conn, app.now_utc)
    coffee_id = next(i["id"] for i in app.table("items") if i["title"] == "Coffee")
    out = tried(app, ("drop", {"id": coffee_id}))
    assert [s["title"] for s in out["sooner"]] == ["Essay"] and out["said"].endswith("Essay less late")


def test_routines_are_left_out_of_when_the_days_work_ends(app: App) -> None:
    app.do("series_add", title="Lunch", preset="Routine", every="day", release_offset_min=450, due_offset_min=630,
           min_min=30, ideal_min=30, max_min=30)  # fmt: skip
    busy(app, ("2026-10-19T09:00", "2026-10-19T18:00"))
    replan(app.conn, app.now_utc)
    out = tried(app, coffee("19:00", "20:00"))
    assert out["verdict"] == "fits" and out["later_days"] == []


def test_a_shove_and_a_days_limits_are_said_in_your_words_however_theyre_sent(app: App) -> None:
    out = tried(
        app,
        ("shove", {"range": "14:00-17:00 +0d", "decision": "ask"}),
        ("shove", {"range": "14:00-17:00 2026-10-21"}),
        ("shove", {"range": "day thu fri"}),
        ("shove", {"range": "whenever"}),
        ("day_override", {"date": "2026-10-19", "cap_hours": 4}),
        ("day_override", {"date": "2026-11-05", "cap_hours": 4}),
    )
    assert [c["said"] for c in out["changes"]] == [
        "Keep today 2–5pm free",
        "Keep Wed, Oct 21, 2–5pm free",
        "Keep all of Thu, Oct 22 and all of Fri, Oct 23 free",
        "Keep that time free",
        "Change today's limits",
        "Change Thu, Nov 5's limits",
    ]


# 23 Dec, the audit: a repeat deleted or changed while trying was saved for real, on its calendar too, under a panel
# saying "Nothing is saved"; and a tried "repeat" was said by that bare word


def gym(app: App) -> dict:
    app.do("series_add", title="Gym", every="mon,wed,fri", when="fixed", start="2026-10-19T17:00",
           end="2026-10-19T18:00")  # fmt: skip
    app.do("materialize")
    replan(app.conn, app.now_utc)
    return {i["start_utc"]: i for i in app.table("items") if i["title"] == "Gym"}


def test_a_repeat_deleted_or_changed_is_tried_and_said_not_saved(app: App) -> None:
    times = gym(app)
    wednesday = times["2026-10-21T21:00Z"]
    series = wednesday["series_id"]
    shown = lambda out: sorted(f["start"][:10] for f in out["plan"]["fixed"] if f["title"] == "Gym")  # noqa: E731
    before = (app.table("items"), app.table("series"))
    out = tried(app, ("series_delete", {"id": series, "from_id": wednesday["id"]}))
    assert [(c["said"], c["error"]) for c in out["changes"]] == [("Delete Gym from Wed 5pm on", None)]
    assert shown(out) == ["2026-10-19"]
    out = tried(app, ("series_edit", {"id": series, "every": "tue,thu", "from_date": "2026-10-21"}))
    assert [(c["said"], c["error"]) for c in out["changes"]] == [("Change Gym to every Tue and Thu, from Wed on", None)]
    # every time of it, past the days asked for too (24 Dec, the audit: the old ones were drawn)
    assert shown(out)[:4] == ["2026-10-19", "2026-10-22", "2026-10-27", "2026-10-29"]
    assert {date.fromisoformat(day).weekday() for day in shown(out)[1:]} == {1, 3}
    whole = tried(app, ("series_delete", {"id": series}), ("series_edit", {"id": 999, "every": "tue"}))
    assert [c["said"] for c in whole["changes"]] == [
        "Delete Gym, every time to come",
        "Change a repeat to every Tuesday",
    ]
    assert (app.table("items"), app.table("series")) == before


def test_a_repeat_kept_deleted_goes_as_one_change(app: App) -> None:
    wednesday = gym(app)["2026-10-21T21:00Z"]
    change = {"command": "series_delete", "input": {"id": wednesday["series_id"], "from_id": wednesday["id"]}}
    app.do("whatif_keep", changes=[change])
    open_times = lambda: [i for i in app.table("items") if i["title"] == "Gym" and i["status"] == "todo"]  # noqa: E731
    assert len(open_times()) == 1
    app.do("undo", command_id=app.table("command_log")[-1]["id"])
    assert len(open_times()) > 1


def test_keeping_says_which_items_each_change_made(app: App) -> None:
    """A change tried while Keep is on its way names what was kept: by its own id, once there is one."""
    changes = [{"command": "add", "input": {"text": "laundry ~1h"}}, {"command": "shove", "input": {"range": "30m"}},
               {"command": "add", "input": {"text": "dishes ~1h"}}]  # fmt: skip
    out = app.do("whatif_keep", changes=changes)
    ids = {i["title"]: i["id"] for i in app.table("items")}
    assert out["made"][0] == [ids["laundry"]] and out["made"][2] == [ids["dishes"]]


# 24 Dec, the audit: the list of what you're trying named a day by its weekday only, so a dentist on Nov 20 was "Fri
# 2pm", an event moved a week read as the time it already had, and a repeating to-do was "due Sat 4am". They're said as
# everywhere else: with the date from a week out, and a due when your day turns as the end of the day before.

FRI, NEXT_FRI = "2026-10-23", "2026-10-30"


def club(app: App) -> int:
    return app.do("add", title="Club", when="fixed", start=f"{FRI}T18:00", end=f"{FRI}T19:00")["item"]["id"]


@pytest.mark.parametrize(
    ("typed", "said"),
    [
        ("dentist nov 20 2pm", "Add dentist, Fri, Nov 20, 2pm"),
        ("dentist oct 25 2pm", "Add dentist, Sun 2pm"),  # six days on
        ("dentist oct 26 2pm", "Add dentist, Mon, Oct 26, 2pm"),  # a week on: not today
        ("lab report ~2h every fri", "Add lab report (2 h), due Fri, end of day (repeating)"),
        ("essay ~3h due thu 5pm", "Add essay (3 h), due Thu 5pm"),
        ("taxes ~2h due nov 30", "Add taxes (2 h), due Mon, Nov 30, 11:59pm"),
    ],
)
def test_a_day_weeks_away_is_said_with_its_date(app: App, typed: str, said: str) -> None:
    assert [c["said"] for c in tried(app, ("add", {"text": typed}))["changes"]] == [said]


def test_an_add_says_the_length_you_typed_and_what_friday_plans_when_you_run_over(app: App) -> None:
    """25 Dec, looked at in a browser: "essay 10h" was "Add essay (13 h)", with nothing to say why."""
    timed(app, 6, 60, 80, preset="Assignment")  # a third over each time
    out = tried(app, ("add", {"text": "essay 3h due thu 5pm"}), ("add", {"text": "reading due thu 5pm"}))
    assert out["changes"][0]["said"] == "Add essay (3 h, Friday plans 4 h), due Thu 5pm"
    assert "Friday plans" not in out["changes"][1]["said"], "a length of Friday's own is what it plans"


def test_a_start_when_your_day_turns_is_said_by_the_clock(app: App) -> None:
    flight = {"title": "Flight", "when": "fixed", "start": "2026-10-22T04:00", "end": "2026-10-22T07:00"}
    assert tried(app, ("add", flight))["changes"][0]["said"] == "Add Flight, Thu 4am"


def test_every_change_weeks_away_is_said_with_its_date(app: App) -> None:
    essay = essay_day(app)
    far = app.do("add", title="Recital", when="fixed", start=f"{NEXT_FRI}T18:00", end=f"{NEXT_FRI}T19:00")["item"]["id"]
    out = tried(
        app,
        ("edit", {"id": club(app), "start": f"{NEXT_FRI}T18:00", "end": f"{NEXT_FRI}T19:00"}),
        ("event_choice", {"id": far, "choice": "skip"}),
        ("pin", {"id": essay, "start": "2026-11-06T14:00"}),
        ("skip", {"id": far}),
    )
    assert [c["said"] for c in out["changes"]] == [
        "Move Club to Fri, Oct 30, 6pm",
        "Skip Recital, Fri, Oct 30, 6pm",
        "Plan Essay at Fri, Nov 6, 2pm",
        "Skip Recital, Fri, Oct 30, 6pm",
    ]


def test_a_repeat_changed_from_a_day_weeks_away_says_its_date(app: App) -> None:
    times = gym(app)
    series = times["2026-10-21T21:00Z"]["series_id"]
    late = next(i for at, i in sorted(times.items()) if at >= "2026-10-28")
    out = tried(app, ("series_edit", {"id": series, "every": "tue,thu", "from_date": "2026-11-04"}))
    assert out["changes"][0]["said"] == "Change Gym to every Tue and Thu, from Wed, Nov 4 on"
    out = tried(app, ("series_delete", {"id": series, "from_id": late["id"]}))
    assert out["changes"][0]["said"] == "Delete Gym from Wed, Oct 28, 5pm on"


# 24 Dec, the audit: an event's bottom edge dragged down was said as "Move Dinner to Wed 6pm", the time it already had.


@pytest.mark.parametrize(
    ("start", "end", "said"),
    [
        ("2026-10-21T18:00", "2026-10-21T21:00", "Make Dinner end at 9pm"),
        ("2026-10-21T18:00", "2026-10-22T01:00", "Make Dinner end at Thu 1am"),
        ("2026-10-21T17:00", "2026-10-21T19:00", "Make Dinner start at 5pm"),
        ("2026-10-21T19:00", "2026-10-21T20:00", "Move Dinner to Wed 7pm"),
        ("2026-10-21T17:00", "2026-10-21T20:00", "Move Dinner to Wed 5pm"),
    ],
)
def test_an_event_made_longer_or_shorter_is_said_by_the_edge_that_moved(
    app: App, start: str, end: str, said: str
) -> None:
    dinner = app.do("add", title="Dinner", when="fixed", start="2026-10-21T18:00", end="2026-10-21T19:00")["item"]["id"]
    assert tried(app, ("edit", {"id": dinner, "start": start, "end": end}))["changes"][0]["said"] == said


def test_an_event_tried_twice_is_said_by_what_each_change_did(app: App) -> None:
    dinner = app.do("add", title="Dinner", when="fixed", start="2026-10-21T18:00", end="2026-10-21T19:00")["item"]["id"]
    out = tried(
        app,
        ("edit", {"id": dinner, "start": "2026-10-21T19:00", "end": "2026-10-21T20:00"}),
        ("edit", {"id": dinner, "start": "2026-10-21T19:00", "end": "2026-10-21T21:00"}),
        ("edit", {"id": dinner, "title": "Dinner with Sam"}),
    )
    assert [c["said"] for c in out["changes"]] == [
        "Move Dinner to Wed 7pm",
        "Make Dinner end at 9pm",
        "Change Dinner with Sam",
    ]
