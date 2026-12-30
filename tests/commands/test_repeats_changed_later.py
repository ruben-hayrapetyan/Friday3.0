"""A repeat changed from one of its times on ("this and later") keeps one of each time, on the days and at the times
you chose (23 Dec, the audit). Monday 19 Oct 2026, 9am in New York."""

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from friday.commands.fetching import sync
from friday.core.items import FieldError
from friday.core.numbers import EACH
from friday.core.time import parse_utc, to_local
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app

VIENNA = "Europe/Vienna"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def read(app: App, google: FakeGoogle, **more: Any) -> None:
    names = [c.split("@")[0] for c in google.calendars_by_id]
    app.do("settings_set", key="gcal", value={"read": names, "trusted": names} | more)
    sync(app.conn, app.now_utc, google=google)


def weekly(app: App, title: str, start: str, end: str, every: str, **more: Any) -> int:
    app.do("add", title=title, when="fixed", start=start, end=end, every=every, **more)
    return app.table("series")[-1]["id"]


def rows(app: App, title: str) -> list[dict]:
    found = [i for i in app.table("items") if i["title"] == title]
    return sorted(found, key=lambda i: (i["start_utc"] or i["due_utc"] or "", i["id"]))


def on(app: App, title: str, day: str) -> int:
    return next(i["id"] for i in rows(app, title) if i["occurrence_date"] == day)


def todo(app: App, title: str, zone: str = "America/New_York") -> list[str]:
    """Its open times on a clock: "Thu 10-29 15:00"."""
    open_ones = [i for i in rows(app, title) if i["status"] == "todo"]
    return [to_local(parse_utc(i["start_utc"]), zone).strftime("%a %m-%d %H:%M") for i in open_ones]


def one_each_day(app: App, title: str) -> None:
    """One of it for each date it stands for, whatever became of that one; still so after the night's job."""
    for _ in range(2):
        held = [i["occurrence_date"] for i in rows(app, title) if i["status"] != "dropped" or i["series_id"]]
        assert [d for d, n in Counter(held).items() if n > 1] == []
        app.do("materialize")


# A later time you've dealt with already isn't made again (a class moved alone was there twice, a skipped one came
# back, and lunch eaten today was to eat again).


def class_with_changes(app: App) -> int:
    series = weekly(app, "Class", "2026-10-20T10:00", "2026-10-20T11:00", "tue,thu")
    app.do("edit", id=on(app, "Class", "2026-10-29"), start="2026-10-29T15:00", end="2026-10-29T16:00")
    app.do("skip", id=on(app, "Class", "2026-11-05"))
    app.do("drop", id=on(app, "Class", "2026-11-12"))
    return series


def dealt_with(app: App) -> None:
    times = todo(app, "Class")
    assert "Thu 10-29 15:00" in times and "Thu 10-29 10:00" not in times
    assert not [t for t in times if t.startswith(("Thu 11-05", "Thu 11-12"))]


def test_a_new_pattern_leaves_the_times_you_changed_skipped_or_dropped(app: App) -> None:
    series = class_with_changes(app)
    app.do("series_edit", id=series, from_date="2026-10-22", every="mon,tue,thu")
    dealt_with(app)
    one_each_day(app, "Class")
    assert "Mon 10-26 10:00" in todo(app, "Class") and "Thu 11-19 10:00" in todo(app, "Class")
    app.do("undo", command_id=app.full("series_edit", payload={"id": app.table("series")[-1]["id"], "from_date":
           "2026-11-16", "every": "tue"}, provisional=False).command_id)  # fmt: skip
    dealt_with(app)


def test_a_moved_weekday_leaves_them_too(app: App) -> None:
    class_with_changes(app)
    tuesday = on(app, "Class", "2026-10-27")
    app.do("edit", id=tuesday, start="2026-10-28T10:00", end="2026-10-28T11:00", from_date="2026-10-27")
    dealt_with(app)
    one_each_day(app, "Class")
    assert "Wed 11-04 10:00" in todo(app, "Class")


def test_a_repeat_moved_from_its_first_time_takes_them_with_it(app: App) -> None:
    weekly(app, "Class", "2026-10-20T10:00", "2026-10-20T11:00", "tue")
    app.do("edit", id=on(app, "Class", "2026-10-27"), start="2026-10-27T15:00", end="2026-10-27T16:00")
    app.do("skip", id=on(app, "Class", "2026-11-03"))
    app.do("edit", id=on(app, "Class", "2026-10-20"), start="2026-10-21T10:00", end="2026-10-21T11:00",
           from_date="2026-10-20")  # fmt: skip
    times = todo(app, "Class")
    assert times[:3] == ["Wed 10-21 10:00", "Tue 10-27 15:00", "Wed 11-11 10:00"]  # the 4 Nov one was skipped
    one_each_day(app, "Class")
    assert len(app.table("series")) == 1


def test_every_day_moved_a_day_with_one_skipped(app: App) -> None:
    weekly(app, "Walk", "2026-10-20T07:00", "2026-10-20T07:30", "day")
    app.do("skip", id=on(app, "Walk", "2026-10-23"))
    app.do("edit", id=on(app, "Walk", "2026-10-20"), start="2026-10-21T07:00", end="2026-10-21T07:30",
           from_date="2026-10-20")  # fmt: skip
    assert todo(app, "Walk")[:4] == ["Wed 10-21 07:00", "Thu 10-22 07:00", "Fri 10-23 07:00", "Sun 10-25 07:00"]
    one_each_day(app, "Walk")


def test_done_today_isnt_to_do_again(app: App) -> None:
    series = app.do("series_add", title="Gym", every="day", duration_min=60)["id"]
    app.do("done", id=on(app, "Gym", "2026-10-19"))
    app.do("series_edit", id=series, duration_min=45, from_date="2026-10-19")
    assert [i["status"] for i in rows(app, "Gym") if i["occurrence_date"] == "2026-10-19"] == ["done"]
    one_each_day(app, "Gym")


def test_lunch_eaten_today_isnt_to_eat_again_at_the_new_time(app: App) -> None:
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("series_add", title="Lunch", preset="Routine", every="day", release_offset_min=450, due_offset_min=630,
           min_min=15, ideal_min=30, max_min=30)  # fmt: skip
    for day in range(12, 19):
        app.do("meal_log", kind="lunch", start=f"2026-10-{day}T14:00", end=f"2026-10-{day}T14:30")
    app.at("2026-10-19T14:40").do("meal_log", kind="lunch", start="2026-10-19T14:00", end="2026-10-19T14:30")
    app.do("meal_use_time", kind="lunch")
    assert [i["status"] for i in rows(app, "Lunch") if i["occurrence_date"] == "2026-10-19"] == ["done"]


def test_times_an_end_put_away_are_made_again_when_it_goes_on(app: App) -> None:
    """Those aren't days you dealt with: a repeat that ended, changed, then going on, has them."""
    google = FakeGoogle({"Work@group": []})
    read(app, google, new_events_to="Work@group")
    series = weekly(app, "Class", "2026-10-20T10:00", "2026-10-20T11:00", "tue")
    app.do("series_end", id=series, last="2026-11-03")
    app.do("series_edit", id=series, from_date="2026-10-27", title="Class", every="tue")
    app.do("series_end", id=app.table("series")[-1]["id"])
    assert {"Tue 11-10 10:00", "Tue 11-17 10:00"} <= set(todo(app, "Class"))
    one_each_day(app, "Class")


# After you move to another timezone: a repeat keeps its own (C87).


def move(app: App, zone: str = VIENNA) -> None:
    app.do("settings_set", key="time", value={"timezone": zone, "horizon_days": 16})


def test_moved_to_another_day_after_a_zone_change_every_time_is_the_one_you_chose(app: App) -> None:
    weekly(app, "Piano", "2026-10-20T14:00", "2026-10-20T15:15", "tue")
    move(app)
    app.do("edit", id=on(app, "Piano", "2026-10-20"), start="2026-10-21T21:00", end="2026-10-21T22:15",
           from_date="2026-10-20")  # fmt: skip
    # 21:00 in Vienna is 3pm in New York, whose clock it keeps: 8pm in the week their clocks are five hours apart
    assert todo(app, "Piano", VIENNA)[:4] == [
        "Wed 10-21 21:00",
        "Wed 10-28 20:00",
        "Wed 11-04 21:00",
        "Wed 11-11 21:00",
    ]
    assert {t[-5:] for t in todo(app, "Piano")} == {"15:00"}
    assert app.table("series")[0]["zone"] == "America/New_York"


@pytest.mark.parametrize("day", ["2026-10-20", "2026-10-27"])
def test_a_move_across_midnight_only_on_its_own_clock(app: App, day: str) -> None:
    """Tuesday 8pm in New York is Wednesday 1am or 2am in Vienna: changed to 8pm that Wednesday, it was refused."""
    weekly(app, "Movie", "2026-10-20T20:00", "2026-10-20T22:00", "tue")
    move(app)
    wednesday = f"2026-10-{int(day[-2:]) + 1}"
    app.do("edit", id=on(app, "Movie", day), start=f"{wednesday}T20:00", end=f"{wednesday}T22:00", from_date=wednesday)
    times = [t for t in todo(app, "Movie", VIENNA) if t[4:9] >= wednesday[5:]]
    assert times[0] == f"Wed {wednesday[5:]} 20:00" and {t[:3] for t in times} == {"Wed"}
    one_each_day(app, "Movie")


def test_a_whole_day_repeat_moved_after_a_zone_change(app: App) -> None:
    weekly(app, "Trip", "2026-10-20T00:00", "2026-10-21T00:00", "tue")
    move(app)
    app.do("edit", id=on(app, "Trip", "2026-10-27"), start="2026-10-28T00:00", end="2026-10-29T00:00",
           from_date="2026-10-27")  # fmt: skip
    assert todo(app, "Trip", VIENNA)[1:4] == ["Wed 10-28 00:00", "Wed 11-04 00:00", "Wed 11-11 00:00"]


def test_a_new_pattern_for_a_late_evening_repeat_is_on_the_days_you_chose(app: App) -> None:
    """Tuesday 8pm in New York, Wednesday 1am in Vienna: every other Wednesday came out on Thursdays."""
    series = weekly(app, "Movie", "2026-10-20T20:00", "2026-10-20T22:00", "tue")
    move(app)
    app.do("series_edit", id=series, from_date="2026-10-28", start="2026-10-28T01:00", end="2026-10-28T03:00",
           every="rrule:FREQ=WEEKLY;INTERVAL=2;BYDAY=WE")  # fmt: skip
    assert todo(app, "Movie", VIENNA)[:4] == [
        "Wed 10-21 02:00",
        "Wed 10-28 01:00",
        "Wed 11-11 02:00",
        "Wed 11-25 02:00",
    ]
    one_each_day(app, "Movie")


def test_a_later_change_reaches_the_time_you_opened(app: App) -> None:
    """The page sends the day it shows, Wednesday, for the repeat's own Tuesday: that one kept its old name."""
    weekly(app, "Movie", "2026-10-20T20:00", "2026-10-20T22:00", "tue")
    move(app)
    app.do("edit", id=on(app, "Movie", "2026-10-27"), title="Film", from_date="2026-10-28")
    assert todo(app, "Film", VIENNA)[0] == "Wed 10-28 01:00" and todo(app, "Movie", VIENNA) == ["Wed 10-21 02:00"]


# Every other week, moved over a week's end.


@pytest.mark.parametrize(
    ("first", "to", "then"),
    [
        ("2026-10-25", "2026-10-26", ["Mon 10-26", "Mon 11-09", "Mon 11-23"]),  # Sunday to Monday
        ("2026-10-23", "2026-10-26", ["Mon 10-26", "Mon 11-09", "Mon 11-23"]),  # Friday to Monday
        ("2026-10-26", "2026-10-25", ["Sun 10-25", "Sun 11-08", "Sun 11-22"]),  # and back over it
        ("2026-10-21", "2026-10-22", ["Thu 10-22", "Thu 11-05", "Thu 11-19"]),  # inside a week, as before
    ],
)
def test_every_other_week_stays_two_weeks_apart(app: App, first: str, to: str, then: list[str]) -> None:
    day = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[to_local(parse_utc(f"{first}T12:00Z"), "UTC").weekday()]
    weekly(app, "Club", f"{first}T18:00", f"{first}T19:00", f"2w {day}")
    app.do("edit", id=on(app, "Club", first), start=f"{to}T18:00", end=f"{to}T19:00", from_date=first)
    assert [t[:9] for t in todo(app, "Club")[:3]] == then
    one_each_day(app, "Club")


def test_a_later_one_too(app: App) -> None:
    weekly(app, "Club", "2026-10-25T18:00", "2026-10-25T19:00", "2w sun")
    app.do("edit", id=on(app, "Club", "2026-11-08"), start="2026-11-09T18:00", end="2026-11-09T19:00",
           from_date="2026-11-08")  # fmt: skip
    assert [t[:9] for t in todo(app, "Club")[:4]] == ["Sun 10-25", "Mon 11-09", "Mon 11-23", "Mon 12-07"]


def test_with_other_days_a_move_stays_in_its_week_or_says_why(app: App) -> None:
    weekly(app, "Club", "2026-10-27T18:00", "2026-10-27T19:00", "rrule:freq=weekly;interval=2;byday=tu,su")
    with pytest.raises(FieldError, match="Club is on other days of those weeks too"):
        app.do("edit", id=on(app, "Club", "2026-11-01"), start="2026-11-02T18:00", end="2026-11-02T19:00",
               from_date="2026-11-01")  # fmt: skip
    app.do("edit", id=on(app, "Club", "2026-10-27"), start="2026-10-28T18:00", end="2026-10-28T19:00",
           from_date="2026-10-27")  # fmt: skip
    assert [t[:9] for t in todo(app, "Club")[:4]] == ["Wed 10-28", "Sun 11-01", "Wed 11-11", "Sun 11-15"]


# The first time of all: the repeat itself changes, with no empty one left beside it.


def test_a_new_pattern_from_the_very_first_time_is_the_same_repeat(app: App) -> None:
    series = weekly(app, "Club", "2026-10-27T10:00", "2026-10-27T11:00", "tue", calendar="")
    app.do("edit", id=on(app, "Club", "2026-11-03"), start="2026-11-03T15:00", end="2026-11-03T16:00")
    app.do("series_edit", id=series, from_date="2026-10-27", start="2026-10-27T10:00", end="2026-10-27T11:00",
           every="tue,thu")  # fmt: skip
    (row,) = app.do("series_list")
    assert (row["id"], row["pattern"], row["ends"]) == (series, "Every Tue and Thu", None)
    assert todo(app, "Club")[:4] == ["Tue 10-27 10:00", "Thu 10-29 10:00", "Tue 11-03 15:00", "Thu 11-05 10:00"]
    one_each_day(app, "Club")


def test_so_on_a_calendar_too(app: App) -> None:
    google = FakeGoogle({"Work@group": []})
    read(app, google, new_events_to="Work@group")
    series = weekly(app, "Club", "2026-10-27T10:00", "2026-10-27T11:00", "tue")
    from friday.commands.eventwrites import write_events  # noqa: PLC0415

    write_events(app.conn, app.now_utc, google=google)
    app.do("series_edit", id=series, from_date="2026-10-27", start="2026-10-27T12:00", end="2026-10-27T13:00",
           every="tue,thu")  # fmt: skip
    write_events(app.conn, app.now_utc, google=google)
    at_noon = sorted(e["start"]["dateTime"][:16] for e in google.calendars_by_id["Work@group"])
    assert at_noon[:3] == ["2026-10-27T12:00", "2026-10-29T12:00", "2026-11-03T12:00"]
    assert len(at_noon) == len(todo(app, "Club")) and len(app.table("series")) == 1


# A to-do made to repeat, and one whose start changes.


@pytest.mark.parametrize("every", ["week", "sat", "day"])
def test_a_to_do_with_no_due_is_the_first_of_its_repeat(app: App, every: str) -> None:
    item = app.do("add", title="Clean room", duration_min=30)["item"]["id"]
    app.do("repeat", id=item, every=every)
    first, second, *_ = sorted(rows(app, "Clean room"), key=lambda i: i["occurrence_date"])
    assert (first["id"], first["occurrence_n"], first["detached"]) == (item, 1, 0)
    assert first["due_utc"] and first["due_utc"] < second["due_utc"] and first["release_utc"]
    assert first["occurrence_date"] == ("2026-10-24" if every == "sat" else "2026-10-19")
    one_each_day(app, "Clean room")


@pytest.mark.parametrize("every", ["week", "month"])
def test_a_later_start_keeps_the_due_of_those_to_come(app: App, every: str) -> None:
    app.do("series_add", title="Vacuum", every=every, duration_min=30)
    item = on(app, "Vacuum", "2026-10-19")
    due = next(i["due_utc"] for i in rows(app, "Vacuum") if i["id"] == item)
    app.do("edit", id=item, release="2026-10-19T12:00", from_date="2026-10-19")
    app.at("2027-02-01T09:00").do("materialize")
    made = [i for i in rows(app, "Vacuum") if i["occurrence_date"] > "2027-01-01"]
    assert made and all(i["due_utc"] and i["due_utc"] > i["release_utc"] for i in made)
    assert next(i["due_utc"] for i in app.table("items") if i["id"] == item) == due


# A calendar's own repeat, which ends there or here.


def class_that_ends(app: App, rule: str) -> tuple[FakeGoogle, int]:
    days = ["2026-10-22", "2026-10-29", "2026-11-05", "2026-11-12"]
    held = [event(f"c1_{n}", "Class", f"{d}T19:30", f"{d}T20:45", recurringEventId="c1") for n, d in enumerate(days)]
    google = FakeGoogle({"Work@group": held}, rules={"c1": rule})
    read(app, google)
    return google, app.table("series")[0]["id"]


def test_the_end_a_calendar_gives_its_repeat_is_its_end(app: App) -> None:
    class_that_ends(app, "FREQ=WEEKLY;BYDAY=TH;UNTIL=20261113T004500Z")  # 12 Nov, 7:45pm in New York
    (row,) = app.do("series_list")
    assert (row["ends"], row["left"]) == ("2026-11-12", 4) and row["pattern"].startswith("Every Thursday until Nov 12")
    app.at("2026-11-14T09:00")
    assert app.do("series_list") == []  # over: it leaves the list, as Friday's own does (4 Dec)


def test_a_calendars_count_is_said_and_never_taken_for_an_end(app: App) -> None:
    class_that_ends(app, "FREQ=WEEKLY;BYDAY=TH;COUNT=10")  # it may have begun before Friday first read it
    (row,) = app.do("series_list")
    assert row["ends"] is None and ", 10 times" in row["pattern"]


@pytest.mark.parametrize(("last", "ends"), [("2026-11-05", "Nov 5"), ("2026-12-24", "Nov 12")])
def test_an_end_you_set_is_the_one_said_the_earlier_of_the_two(app: App, last: str, ends: str) -> None:
    _, series = class_that_ends(app, "FREQ=WEEKLY;BYDAY=TH;UNTIL=20261113T004500Z")
    said = app.do("series_end", id=series, last=last)["description"]
    assert said == f"Every Thursday until {ends}"
    assert app.do("series_list")[0]["pattern"].startswith(said)


# A deleted repeat's calendar isn't the next one's.


def test_a_new_repeat_goes_where_new_events_go_whatever_was_deleted_before(app: App) -> None:
    google = FakeGoogle({"Work@group": []})
    read(app, google, new_events_to="Work@group")
    private = weekly(app, "Private", "2026-10-20T10:00", "2026-10-20T11:00", "tue", calendar="")
    deleted = app.full("series_delete", payload={"id": private}, provisional=False).command_id
    app.do("undo", command_id=deleted)
    assert json.loads(next(r["value"] for r in app.table("kv") if r["key"] == "series_calendars")) == {
        str(private): ""}  # fmt: skip
    app.do("series_delete", id=private)
    chess = weekly(app, "Chess", "2026-10-20T10:00", "2026-10-20T11:00", "tue")
    assert (chess == private or private > EACH) and len(app.table("event_writes")) == len(rows(app, "Chess"))


def test_one_deleted_before_this_leaves_nothing_behind_either(app: App) -> None:
    google = FakeGoogle({"Work@group": []})
    read(app, google, new_events_to="Work@group")
    app.conn.execute("INSERT INTO kv (user_id, key, value) VALUES (1, 'series_calendars', '{\"1\": \"\"}')")
    weekly(app, "Chess", "2026-10-20T10:00", "2026-10-20T11:00", "tue")
    assert len(app.table("event_writes")) == len(rows(app, "Chess"))


# 24 Dec, the audit: a new pattern set together with an earlier day lost the very day you set.


def gym(app: App, every: str = "wed", **more: Any) -> int:
    return weekly(app, "Gym", "2026-10-21T19:00", "2026-10-21T20:00", every, **more)


@pytest.mark.parametrize(
    ("start", "every", "then"),
    [
        ("2026-10-27", "tue,thu", ["Wed 10-21", "Tue 10-27", "Thu 10-29", "Tue 11-03"]),
        ("2026-10-27", "tue", ["Wed 10-21", "Tue 10-27", "Tue 11-03", "Tue 11-10"]),
        ("2026-10-26", "day", ["Wed 10-21", "Mon 10-26", "Tue 10-27", "Wed 10-28"]),
        ("2026-10-30", "fri", ["Wed 10-21", "Fri 10-30", "Fri 11-06", "Fri 11-13"]),  # later, as before
        ("2026-10-21", "day", ["Wed 10-21", "Thu 10-22", "Fri 10-23", "Sat 10-24"]),  # one that's there already stays
    ],
)
def test_a_new_pattern_begins_on_the_earlier_day_you_set(app: App, start: str, every: str, then: list[str]) -> None:
    series = gym(app)
    app.do("series_edit", id=series, from_date="2026-10-28", start=f"{start}T19:00", end=f"{start}T20:00", every=every)
    assert [t[:9] for t in todo(app, "Gym")[:4]] == then
    one_each_day(app, "Gym")


def test_so_from_its_very_first_time(app: App) -> None:
    series = gym(app)
    app.do("series_edit", id=series, from_date="2026-10-21", start="2026-10-20T19:00", end="2026-10-20T20:00",
           every="tue,thu")  # fmt: skip
    assert [t[:9] for t in todo(app, "Gym")[:3]] == ["Tue 10-20", "Thu 10-22", "Tue 10-27"]
    assert len(app.table("series")) == 1


def test_one_that_ends_after_so_many_times_still_has_as_many(app: App) -> None:
    series = gym(app, "rrule:FREQ=WEEKLY;BYDAY=WE;COUNT=5")
    app.do("series_edit", id=series, from_date="2026-10-28", start="2026-10-27T19:00", end="2026-10-27T20:00",
           every="rrule:FREQ=WEEKLY;BYDAY=TU;COUNT=5")  # fmt: skip
    assert len(todo(app, "Gym")) == 5


# 24 Dec, the audit: this week's time moved alone, then made the pattern ("Every week on Thursday"), was there twice.
# 24 Dec, the user's answer: one week's moved to 6pm and made the pattern makes the later weeks 6pm too (they kept their
# old 7pm).


def moved_alone(app: App, to: str, day: str = "2026-10-28", at: int = 18) -> int:
    item = on(app, "Gym", day)
    app.do("edit", id=item, start=f"{to}T{at}:00", end=f"{to}T{at + 1}:00")
    return item


@pytest.mark.parametrize(
    ("to", "every", "then"),
    [
        ("2026-10-29", "thu", ["Wed 10-21 19:00", "Thu 10-29 18:00", "Thu 11-05 18:00"]),  # moved later
        ("2026-10-26", "mon", ["Wed 10-21 19:00", "Mon 10-26 18:00", "Mon 11-02 18:00"]),  # or earlier
        ("2026-10-27", "tue,wed", ["Wed 10-21 19:00", "Tue 10-27 18:00", "Wed 10-28 18:00"]),  # its old day too
        (
            "2026-10-28",
            "wed,fri",
            ["Wed 10-21 19:00", "Wed 10-28 18:00", "Fri 10-30 18:00"],
        ),  # only its hour, as before
    ],
)
def test_the_time_you_moved_is_the_first_of_the_new_pattern(app: App, to: str, every: str, then: list[str]) -> None:
    series = gym(app)
    item = moved_alone(app, to)
    app.do("series_edit", id=series, from_date=to, every=every)
    assert todo(app, "Gym")[:3] == then
    assert next(i for i in rows(app, "Gym") if i["id"] == item)["series_id"] == app.table("series")[-1]["id"]
    for _ in range(2):  # and the night makes none beside it
        assert len({t[:9] for t in todo(app, "Gym")}) == len(todo(app, "Gym"))
        app.do("materialize")


def test_the_later_weeks_are_as_long_as_the_one_you_moved(app: App) -> None:
    series = gym(app)
    app.do("edit", id=on(app, "Gym", "2026-10-28"), start="2026-10-29T18:00", end="2026-10-29T19:30")
    app.do("series_edit", id=series, from_date="2026-10-29", every="thu", location="Teagle")
    later = [i for i in rows(app, "Gym") if (i["occurrence_date"] or "") >= "2026-10-29"]
    assert {parse_utc(i["end_utc"]) - parse_utc(i["start_utc"]) for i in later} == {90}
    assert {i["location"] for i in later} == {"Teagle"}
    app.do("series_edit", id=later[0]["series_id"], from_date="2026-11-05", title="Climbing")  # and they stay so
    assert todo(app, "Climbing")[:2] == ["Thu 11-05 18:00", "Thu 11-12 18:00"]


def test_so_for_one_moved_on_another_places_clock(app: App) -> None:
    """After a move to Vienna: 6pm there, on the repeat's New York clock."""
    series = gym(app)
    app.do("settings_set", key="time", value={"timezone": VIENNA})
    app.do("edit", id=on(app, "Gym", "2026-10-28"), start="2026-10-29T18:00", end="2026-10-29T19:00")
    app.do("series_edit", id=series, from_date="2026-10-29", every="thu")
    assert todo(app, "Gym", VIENNA)[1:3] == ["Thu 10-29 18:00", "Thu 11-05 19:00"]  # New York's clocks go back 1 Nov


def test_a_pattern_without_its_day_leaves_the_later_ones_as_they_were(app: App) -> None:
    series = gym(app)
    moved_alone(app, "2026-10-29")
    app.do("series_edit", id=series, from_date="2026-10-29", every="mon")
    assert todo(app, "Gym")[:3] == ["Wed 10-21 19:00", "Thu 10-29 18:00", "Mon 11-02 19:00"]


def test_what_you_set_with_the_pattern_is_on_that_time_too(app: App) -> None:
    series = gym(app)
    item = moved_alone(app, "2026-10-29")
    app.do("series_edit", id=series, from_date="2026-10-29", every="thu", title="Gym", start="2026-10-29T17:00",
           end="2026-10-29T17:45", location="Teagle")  # fmt: skip
    assert todo(app, "Gym")[:3] == ["Wed 10-21 19:00", "Thu 10-29 17:00", "Thu 11-05 17:00"]
    assert next(i for i in rows(app, "Gym") if i["id"] == item)["location"] == "Teagle"
    app.do("edit", id=on(app, "Gym", "2026-11-05"), start="2026-11-05T16:00", end="2026-11-05T17:00",
           from_date="2026-10-29")  # fmt: skip
    assert todo(app, "Gym")[1] == "Thu 10-29 16:00"  # one of the repeat's own again: a later change takes it along


def test_the_only_time_there_was_leaves_no_empty_repeat_behind(app: App) -> None:
    series = gym(app)
    moved_alone(app, "2026-10-22", day="2026-10-21")
    app.do("series_edit", id=series, from_date="2026-10-22", every="thu")
    assert todo(app, "Gym")[:2] == ["Thu 10-22 18:00", "Thu 10-29 18:00"]
    assert [r["pattern"] for r in app.do("series_list")] == ["Every Thursday"]


def test_a_time_between_them_stays(app: App) -> None:
    """Wednesday's moved past Thursday's to Friday, and Fridays from there on: Thursday's is before that."""
    series = gym(app, "wed,thu")
    moved_alone(app, "2026-10-30")
    app.do("series_edit", id=series, from_date="2026-10-30", every="fri")
    assert todo(app, "Gym")[:5] == [
        "Wed 10-21 19:00", "Thu 10-22 19:00", "Thu 10-29 19:00", "Fri 10-30 18:00", "Fri 11-06 18:00"
    ]  # fmt: skip


def test_one_moved_onto_another_of_its_days_isnt_taken_for_that_days_own(app: App) -> None:
    series = gym(app, "mon,wed")
    moved_alone(app, "2026-10-28", day="2026-10-26")
    app.do("series_edit", id=series, from_date="2026-10-28", every="wed")
    assert todo(app, "Gym")[1:4] == ["Wed 10-28 18:00", "Wed 10-28 19:00", "Wed 11-04 19:00"]


# 24 Dec, the audit: a time moved alone to another day, then moved again with the later ones, was refused ("repeats on
# set dates") or moved the wrong weekday and doubled one.


def test_a_time_moved_alone_can_take_the_later_ones_along(app: App) -> None:
    gym(app)
    item = moved_alone(app, "2026-10-29")
    app.do("edit", id=item, start="2026-10-30T18:00", end="2026-10-30T19:00", from_date="2026-10-29")
    assert todo(app, "Gym")[:4] == ["Wed 10-21 19:00", "Fri 10-30 18:00", "Fri 11-06 18:00", "Fri 11-13 18:00"]
    one_each_day(app, "Gym")
    app.do("edit", id=on(app, "Gym", "2026-11-06"), title="Climbing", from_date="2026-10-30")
    assert todo(app, "Climbing")[0] == "Fri 10-30 18:00"  # one of the repeat's own again


def test_it_moves_its_own_weekday_not_the_one_it_was_put_on(app: App) -> None:
    gym(app, "mon,wed")
    item = moved_alone(app, "2026-10-28", day="2026-10-26", at=9)
    app.do("edit", id=item, start="2026-10-29T09:00", end="2026-10-29T10:00", from_date="2026-10-28")
    assert [t[:9] for t in todo(app, "Gym")[:5]] == [
        "Wed 10-21", "Wed 10-28", "Thu 10-29", "Wed 11-04", "Thu 11-05"
    ]  # fmt: skip
    one_each_day(app, "Gym")


def test_moved_back_to_its_own_day_only_the_hour_changes(app: App) -> None:
    gym(app)
    item = moved_alone(app, "2026-10-29")
    app.do("edit", id=item, start="2026-10-28T17:00", end="2026-10-28T18:00", from_date="2026-10-29")
    assert todo(app, "Gym")[:3] == ["Wed 10-21 19:00", "Wed 10-28 17:00", "Wed 11-04 17:00"]
    one_each_day(app, "Gym")


# 24 Dec, the audit: a to-do's gap ("at least 5 days after the last") was forgotten when its pattern changed.


def test_the_days_apart_go_along_with_a_new_pattern(app: App) -> None:
    laundry = app.do("series_add", title="Laundry", every="week", duration_min=60)["id"]
    app.do("series_spacing", id=laundry, days=5)
    app.at("2026-11-04T09:00").do("series_edit", id=laundry, every="tue")
    assert [(r["pattern"], r["min_gap_days"]) for r in app.do("series_list")][-1] == ("Every Tuesday", 5)
    gym(app)
    app.do("series_spacing", id=app.table("series")[-1]["id"], days=5)
    app.do("edit", id=on(app, "Gym", "2026-11-11"), start="2026-11-12T19:00", end="2026-11-12T20:00",
           from_date="2026-11-11")  # fmt: skip
    assert app.table("series")[-1]["min_gap_days"] == 5


# 24 Dec, the audit: 30 minutes read this morning, and Reading made 45 minutes from today on, had all 45 still to do.


def reading(app: App, minutes: int = 30) -> tuple[int, int]:
    series = app.do("series_add", title="Reading", every="day", duration_min=60)["id"]
    item = on(app, "Reading", "2026-10-19")
    app.do("log", id=item, start="2026-10-19T08:00", end=f"2026-10-19T08:{minutes}")
    return series, item


def test_todays_work_counts_toward_its_new_length(app: App) -> None:
    series, item = reading(app)
    app.do("series_edit", id=series, duration_min=45, from_date="2026-10-19")
    (today,) = [i for i in app.do("items") if i["title"] == "Reading" and i["id"] == item]
    assert (today["done_min"], today["duration_min"]) == (30, 45)
    one_each_day(app, "Reading")
    assert app.table("items")[0]["series_id"] == app.table("series")[-1]["id"]


def test_a_new_pattern_without_today_keeps_the_time_you_put_in_all_the_same(app: App) -> None:
    series, item = reading(app)
    app.do("series_edit", id=series, every="tue,thu", from_date="2026-10-19")
    assert next(i for i in rows(app, "Reading") if i["id"] == item)["status"] == "dropped"
    assert app.table("progress")[0]["item_id"] == item
    assert not [i for i in rows(app, "Reading") if i["status"] == "todo" and i["occurrence_date"] == "2026-10-19"]


# 24 Dec, the audit: a repeating to-do's due taken off from a day on was an error inside Friday, or was kept.


@pytest.mark.parametrize("how", ["edit", "series_edit"])
def test_taking_the_due_off_leaves_each_time_its_own_window(app: App, how: str) -> None:
    app.do("add", title="Reflection", duration_min=30, due="2026-10-23T17:00", every="fri")
    app.do("series_add", title="Plain", duration_min=30, every="fri")  # one that never had a due of its own
    item, series = on(app, "Reflection", "2026-10-30"), app.table("series")[0]["id"]
    whose = {"id": item} if how == "edit" else {"id": series, "every": "fri"}
    app.do(how, due=None, from_date="2026-10-30", **whose)
    dues = {i["occurrence_date"]: i["due_utc"] for i in rows(app, "Reflection") if i["status"] == "todo"}
    plain = {i["occurrence_date"]: i["due_utc"] for i in rows(app, "Plain")}
    assert dues.pop("2026-10-23") == "2026-10-23T21:00Z"  # before that day: as it was
    assert dues == {d: plain[d] for d in dues} and "2026-10-30" in dues


def test_taking_the_due_off_one_that_opens_at_an_hour_still_gives_it_an_end(app: App) -> None:
    app.do("series_add", title="Lunch", every="day", duration_min=30, release_offset_min=450, due_offset_min=630)
    app.do("edit", id=on(app, "Lunch", "2026-10-20"), due=None, from_date="2026-10-20")
    later = [i for i in rows(app, "Lunch") if i["occurrence_date"] >= "2026-10-20"]
    assert all(i["due_utc"] and i["due_utc"] > i["release_utc"] for i in later)
    app.do("edit", id=on(app, "Lunch", "2026-10-21"), release=None, from_date="2026-10-21")
    from_its_day = next(i for i in rows(app, "Lunch") if i["occurrence_date"] == "2026-10-22")
    assert from_its_day["release_utc"] == "2026-10-22T08:00Z"  # 4am, when its day begins


def test_an_event_cant_lose_its_start_and_is_said_so(app: App) -> None:
    gym(app)
    with pytest.raises(FieldError, match="say when it starts and ends"):
        app.do("edit", id=on(app, "Gym", "2026-10-28"), start=None, from_date="2026-10-28")


# 24 Dec, the audit: a class that begins on 24 Nov, asked on 19 Oct to be on Tuesdays and Thursdays, began the next day.


def test_a_repeat_not_begun_keeps_its_first_day_when_no_date_is_named(app: App) -> None:
    series = weekly(app, "Class", "2026-11-24T10:00", "2026-11-24T11:00", "tue")
    app.do("series_edit", id=series, every="tue,thu")
    assert todo(app, "Class")[:3] == ["Tue 11-24 10:00", "Thu 11-26 10:00", "Tue 12-01 10:00"]
    assert len(app.table("series")) == 1
    app.at("2026-11-25T09:00").do("series_edit", id=series, every="wed")  # begun: from today, as it was
    assert todo(app, "Class")[:3] == ["Tue 11-24 10:00", "Wed 11-25 10:00", "Wed 12-02 10:00"]
