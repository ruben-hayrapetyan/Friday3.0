"""Deleting a repeat, or switching it off, takes every time of it still to do, the ones changed on their own included
(30 Nov, the user: "i tried deleting armenian conversation hours (every one) and it just didn't work"). A calendar
read on 27 Oct had changed each of its times (a room added), which marked them as changed on their own, and Delete
and Stop left those: it said "switched off" and every time stayed. Only a time you're timing right now stays; what
you did stays as history. Splitting a repeat from a date on still keeps the times you changed by hand."""

import random
from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def times(app: App, title: str, status: str = "todo") -> list[dict]:
    found = [i for i in app.table("items") if i["title"] == title and i["status"] == status]
    return sorted(found, key=lambda i: (i["occurrence_date"], i["occurrence_n"]))


def upcoming(app: App, title: str) -> list[dict]:
    """Its times still to do from today on: what the calendar and the plan show."""
    today = app.local_now()[:10]
    return [i for i in times(app, title) if i["occurrence_date"] >= today]


def weekly(app: App, title: str = "Conversation Hours", calendar: bool = False) -> int:
    made = app.do("series_add", title=title, every="mon,thu", duration_min=60)
    if calendar:  # a calendar's own repeat, as a calendar read leaves it
        app.conn.execute("UPDATE series SET external_id = 'gcal:conv' WHERE id = ?", [made["id"]])
    return made["id"]


def change_each(app: App, title: str, actor: str = "you") -> None:
    """Every time of it changed on its own: a room added to each, as the calendar read of 27 Oct did."""
    was, app.actor = app.actor, actor
    for i in times(app, title):
        app.do("edit", id=i["id"], location="Stimson G25")
    app.actor = was
    assert all(i["detached"] for i in times(app, title))


@pytest.mark.parametrize("calendar", [False, True], ids=["friday's own", "a calendar's"])
def test_delete_takes_every_time_changed_on_its_own(app: App, calendar: bool) -> None:
    series = weekly(app, calendar=calendar)
    change_each(app, "Conversation Hours", actor="sync:Google" if calendar else "you")
    app.do("series_delete", id=series)
    assert upcoming(app, "Conversation Hours") == []


def test_switching_a_repeat_off_takes_them_too(app: App) -> None:
    series = weekly(app)
    change_each(app, "Conversation Hours")
    app.do("series_stop", id=series)
    assert upcoming(app, "Conversation Hours") == []


def test_some_changed_and_some_not_all_go(app: App) -> None:
    series = weekly(app, calendar=True)
    first, *_ = times(app, "Conversation Hours")
    app.do("edit", id=first["id"], location="Stimson G25")
    app.do("series_delete", id=series)
    assert upcoming(app, "Conversation Hours") == []


def test_what_you_did_stays_and_the_one_being_timed_stays(app: App) -> None:
    series = weekly(app)
    change_each(app, "Conversation Hours")
    first, second, *_ = times(app, "Conversation Hours")
    app.do("done", id=first["id"])
    app.do("start", id=second["id"])
    app.do("series_delete", id=series)
    assert [i["id"] for i in times(app, "Conversation Hours", "done")] == [first["id"]]
    assert [i["id"] for i in times(app, "Conversation Hours")] == [second["id"]]  # on the timer: not taken from you


def test_delete_can_be_undone_with_every_time_back(app: App) -> None:
    series = weekly(app)
    change_each(app, "Conversation Hours")
    before = [(i["id"], i["location"]) for i in times(app, "Conversation Hours")]
    deleted = app.full("series_delete", payload={"id": series})
    app.do("undo", command_id=deleted.command_id)
    assert [(i["id"], i["location"]) for i in times(app, "Conversation Hours")] == before


def test_a_calendars_repeat_switched_off_doesnt_touch_the_calendar(app: App) -> None:
    """Switched off in Friday, a calendar's own repeat stays on the calendar (8 Nov: it deleted 12 weeks from
    Google)."""
    series = weekly(app, calendar=True)
    change_each(app, "Conversation Hours", actor="sync:Google")
    app.do("series_delete", id=series)
    assert [w for w in app.table("event_writes") if w["op"] in ("delete", "delete_from")] == []


def test_a_new_time_from_a_date_on_still_keeps_the_times_you_changed_by_hand(app: App) -> None:
    """Splitting a repeat isn't deleting it: a time you changed yourself after the split is yours to keep."""
    weekly(app)
    first, second, third, *_ = times(app, "Conversation Hours")
    app.do("edit", id=third["id"], location="Room 2")
    app.do("edit", id=second["id"], duration_min=90, from_date=second["occurrence_date"])
    kept = next(i for i in app.table("items") if i["id"] == third["id"])
    assert kept["status"] == "todo" and kept["location"] == "Room 2"


@pytest.mark.parametrize("seed", range(6))
def test_random_repeats_deleted_or_switched_off_leave_nothing_to_do(tmp_path: Path, seed: int) -> None:
    """Repeats from Friday or a calendar, some times changed by you or by a calendar read, some done, one perhaps
    timed: deleted or switched off, nothing of them is left to do but the one being timed."""
    rng = random.Random(seed)
    app = new_app(tmp_path)
    made = []
    for n in range(3):
        title = f"Repeat {n}"
        series = weekly(app, title, calendar=rng.random() < 0.5)
        for i in times(app, title):
            roll = rng.random()
            if roll < 0.4:
                was, app.actor = app.actor, rng.choice(("you", "sync:Google"))
                app.do("edit", id=i["id"], location=f"Room {rng.randint(1, 9)}")
                app.actor = was
            elif roll < 0.5:
                app.do("done", id=i["id"])
        made.append((title, series))
    title, _ = rng.choice(made)
    timed = rng.choice(upcoming(app, title)) if rng.random() < 0.5 else None
    if timed:
        app.do("start", id=timed["id"])
    for title, series in made:
        app.do(rng.choice(("series_delete", "series_stop")), id=series)
        left = [i["id"] for i in upcoming(app, title)]
        assert left == ([timed["id"]] if timed and timed["title"] == title else []), (seed, title)
