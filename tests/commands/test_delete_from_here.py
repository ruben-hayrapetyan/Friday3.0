"""Delete → Every one on a time of a repeat deletes that time and every one after it; the times before it stay (1 Dec,
the user: "when i click delete every one i mean delete every one starting from that point on"). It took every time
still to do from the repeat's first, the ones before the time you clicked included. Clicked on the repeat's first
time, it's the whole repeat, as before; with no time named (a repeat's row in Settings), the whole repeat too."""

import random
from pathlib import Path

import pytest

from friday.core.items import FieldError
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def times(app: App, title: str, status: str = "todo") -> list[dict]:
    found = [i for i in app.table("items") if i["title"] == title and i["status"] == status]
    return sorted(found, key=lambda i: (i["occurrence_date"], i["occurrence_n"] or 0))


def weekly(app: App, title: str = "Conversation Hours", calendar: bool = False, every: str = "mon,thu") -> int:
    made = app.do("series_add", title=title, every=every, duration_min=60)
    if calendar:  # a calendar's own repeat, as a calendar read leaves it
        app.conn.execute("UPDATE series SET external_id = 'gcal:conv' WHERE id = ?", [made["id"]])
    return made["id"]


def series_row(app: App, series: int) -> dict | None:
    return next((s for s in app.table("series") if s["id"] == series), None)


# --- the reported case -----------------------------------------------------------------------------------------------


def test_every_one_from_the_time_clicked_on(app: App) -> None:
    series = weekly(app)
    first, second, third, *later = times(app, "Conversation Hours")
    app.do("series_delete", id=series, from_id=third["id"])
    left = times(app, "Conversation Hours")
    assert [i["id"] for i in left] == [first["id"], second["id"]], "the times before it stay, as they were"
    assert all(i["occurrence_date"] < third["occurrence_date"] for i in left)


def test_the_repeat_ends_the_day_before_so_it_doesnt_come_back(app: App) -> None:
    series = weekly(app)
    _, _, third, *_ = times(app, "Conversation Hours")
    app.do("series_delete", id=series, from_id=third["id"])
    row = series_row(app, series)
    assert row is not None and "UNTIL=" in row["rrule"]
    app.do("materialize")  # the nightly job makes the missing times: none from that day on
    assert all(i["occurrence_date"] < third["occurrence_date"] for i in times(app, "Conversation Hours"))
    assert len(times(app, "Conversation Hours")) == 2


def test_from_its_first_time_it_is_the_whole_repeat(app: App) -> None:
    series = weekly(app)
    first, *_ = times(app, "Conversation Hours")
    app.do("series_delete", id=series, from_id=first["id"])
    assert times(app, "Conversation Hours") == []
    assert series_row(app, series) is None


def test_with_no_time_named_it_is_the_whole_repeat(app: App) -> None:
    series = weekly(app)
    app.do("series_delete", id=series)
    assert times(app, "Conversation Hours") == [] and series_row(app, series) is None


def test_the_message_says_from_when(app: App) -> None:
    series = weekly(app)
    _, _, third, *_ = times(app, "Conversation Hours")
    said = app.do("series_delete", id=series, from_id=third["id"])["message"]
    assert said.startswith("Conversation Hours deleted from ") and "times before it stay" in said


# --- what stays, what goes ------------------------------------------------------------------------------------------


def test_times_changed_on_their_own_after_it_go_and_before_it_stay(app: App) -> None:
    series = weekly(app)
    first, second, third, fourth, *_ = times(app, "Conversation Hours")
    for t in (first, fourth):
        app.do("edit", id=t["id"], location="Stimson G25")
    app.do("series_delete", id=series, from_id=third["id"])
    assert [i["id"] for i in times(app, "Conversation Hours")] == [first["id"], second["id"]]


def test_what_you_did_stays_and_the_one_being_timed_stays(app: App) -> None:
    series = weekly(app)
    first, second, third, fourth, *_ = times(app, "Conversation Hours")
    app.do("done", id=first["id"])
    app.do("start", id=fourth["id"])
    app.do("series_delete", id=series, from_id=second["id"])
    assert [i["id"] for i in times(app, "Conversation Hours", "done")] == [first["id"]]
    assert [i["id"] for i in times(app, "Conversation Hours")] == [fourth["id"]]  # on the timer: not taken from you


def test_one_undo_puts_back_every_time_and_the_repeat(app: App) -> None:
    series = weekly(app)
    before_times = [i["id"] for i in times(app, "Conversation Hours")]
    before_rule = series_row(app, series)["rrule"]  # type: ignore[index]
    _, _, third, *_ = times(app, "Conversation Hours")
    deleted = app.full("series_delete", payload={"id": series, "from_id": third["id"]})
    app.do("undo", command_id=deleted.command_id)
    assert [i["id"] for i in times(app, "Conversation Hours")] == before_times
    assert series_row(app, series)["rrule"] == before_rule  # type: ignore[index]


def test_a_time_of_another_repeat_is_refused(app: App) -> None:
    one, other = weekly(app), weekly(app, title="Salsa", every="tue")
    salsa, *_ = times(app, "Salsa")
    with pytest.raises(FieldError):
        app.do("series_delete", id=one, from_id=salsa["id"])
    assert series_row(app, other) is not None and len(times(app, "Conversation Hours")) > 2


# --- on a calendar --------------------------------------------------------------------------------------------------


def test_a_calendars_repeat_stops_from_that_time_and_leaves_the_calendar_alone(app: App) -> None:
    series = weekly(app, calendar=True)
    first, second, third, *_ = times(app, "Conversation Hours")
    app.do("series_delete", id=series, from_id=third["id"])
    assert [i["id"] for i in times(app, "Conversation Hours")] == [first["id"], second["id"]]
    assert [w for w in app.table("event_writes") if w["op"] in ("delete", "delete_from")] == []
    app.do("materialize")
    assert [i["id"] for i in times(app, "Conversation Hours")] == [first["id"], second["id"]]


# --- many repeats, a time clicked at random -------------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(8))
def test_random_repeats_deleted_from_a_time_keep_the_ones_before(tmp_path: Path, seed: int) -> None:
    rnd = random.Random(seed)
    app = new_app(tmp_path)
    days = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    made = []
    for n in range(3):
        title = f"Repeat {n}"
        every = ",".join(rnd.sample(days, rnd.randint(1, 3)))
        series = weekly(app, title=title, calendar=rnd.random() < 0.3, every=every)
        made.append((series, title))
    for i in app.table("items"):  # some changed on their own, some done
        if i["series_id"] and rnd.random() < 0.2:
            app.do("edit", id=i["id"], location="Room 2")
    for series, title in made:
        todo = times(app, title)
        if len(todo) < 2:
            continue
        clicked = rnd.choice(todo)
        before = [i["id"] for i in todo if i["occurrence_date"] < clicked["occurrence_date"]]
        others = {t: [i["id"] for i in times(app, t)] for _, t in made if t != title}
        app.do("series_delete", id=series, from_id=clicked["id"])
        app.do("materialize")
        assert [i["id"] for i in times(app, title)] == before, (seed, title)
        assert {t: [i["id"] for i in times(app, t)] for _, t in made if t != title} == others, "the others untouched"


def test_deleting_an_ongoing_project_still_deletes_its_whole_repeat(app: App) -> None:
    """Ongoing projects delete their repeat through series_delete: given its own input, it failed once that took a
    time to delete from (1 Dec, the web suite's "deletes an ongoing project")."""
    series = app.do("ongoing_add", title="Guitar", hours_per_week=3)["id"]
    assert times(app, "Guitar")
    app.do("ongoing_delete", id=series)
    assert times(app, "Guitar") == [] and series_row(app, series) is None
