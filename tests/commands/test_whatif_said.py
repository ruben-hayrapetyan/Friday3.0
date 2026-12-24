"""What if, each kind of change said in words (a skip, a pin, a shove, a day's limits, an add that can't be made),
a change that makes work less late, and routines left out of when work ends."""

from datetime import date
from pathlib import Path

import pytest

from friday.commands import whatif
from friday.planner.service import replan
from tests.commands.helpers import App, new_app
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
