"""A repeat's times set after you move timezone land where you set them (20 Dec, the user, in Vienna since the 19th:
"asking me about lunch and dinner times constantly").

(Since then meals follow you on a move, test_meals_follow_you.py; a routine left on another clock by a move before
that, as the user's, is what "Use this time" puts right here.)

The cause: a repeat keeps the zone it was made in (C87: a 2pm New York lecture stays 2pm New York time after a move),
but three ways of setting its times wrote numbers read on the clock you're on into that zone. "Use this time" for a
meal wrote "11am" (Vienna) into a New York routine, which made it 11am New York, 5pm in Vienna: the offer came back at
once, and each answer split the routine again. Dragging a repeat's time "this and later", and a new pattern with its
time, did the same.

One idea: a repeat's numbers are on the clock of the zone it records. A meal's learned time is a time on your clock
where you eat, so the routine from then on is on that clock, the same 11am through the weeks the US and Europe change
their clocks apart; a time you drag or type is a moment, written on the repeat's own clock, so a lecture stays on New
York's (C87).

Black box: Monday 19 Oct 2026, 9am in New York; moved to Vienna then (3pm there). Europe's clocks go back on 25 Oct,
the US's on 1 Nov: the week between, Vienna is 5 hours ahead of New York, not 6.
"""

from datetime import date, timedelta
from pathlib import Path

import pytest

from friday.core.items import FieldError
from friday.core.time import parse_utc, to_local
from tests.commands.helpers import TZ, App, new_app

VIENNA = "Europe/Vienna"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 Oct 2026, 9am New York


def move(app: App, zone: str) -> None:
    app.do("settings_set", key="time", value={"timezone": zone, "horizon_days": 16})


def moved_before_meals_followed(app: App, zone: str) -> None:
    """A move made before meals followed you (the user's own to Vienna, 19 Dec): the zone changed, the meals' routines
    stayed on the clock they had. Its own data, written as that Friday left it."""
    app.conn.execute("UPDATE settings SET value = json_set(value, '$.timezone', ?) WHERE key = 'time'", [zone])
    app.conn.commit()
    move(app, zone)  # the zone kept with when (as 19 Dec's Friday did), and the days ahead made


def clock(moment: str, zone: str) -> str:
    return to_local(parse_utc(moment), zone).strftime("%Y-%m-%d %H:%M")


def later(app: App, title: str, field: str, since: str = "2026-10-19") -> dict[str, str]:
    """Each open time's date and `field` (a UTC moment), from `since` on."""
    open_ones = [r for r in app.table("items") if r["title"] == title and r["status"] == "todo" and r[field]]
    return {r["occurrence_date"]: r[field] for r in open_ones if r["occurrence_date"] >= since}


# A meal's time, from what you eat where you are


MEALS = {  # the routine's window in New York (from the 4am day start), and when you eat in Vienna
    "lunch": ("Lunch", 450, 630, "12:15", "12:45", "11:00", "14:00"),
    "dinner": ("Dinner", 810, 990, "19:00", "19:30", "17:45", "20:45"),
}


@pytest.mark.parametrize("kind", MEALS)
def test_using_the_time_you_eat_after_a_move_plans_it_then_and_asks_no_more(app: App, kind: str) -> None:
    title, opens, closes, ate, done, new_start, new_end = MEALS[kind]
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("series_add", title=title, preset="Routine", every="day", release_offset_min=opens, due_offset_min=closes,
           min_min=15, ideal_min=30, max_min=30)  # fmt: skip
    moved_before_meals_followed(app, VIENNA)
    for back in range(1, 8):
        day = date(2026, 10, 19) - timedelta(days=back)
        app.do("meal_log", kind=kind, start=f"{day}T{ate}", end=f"{day}T{done}")
    (offer,) = [t for t in app.do("meals")["times"] if t["kind"] == kind]
    assert (offer["new_start"], offer["new_end"]) == (new_start, new_end)
    app.do("meal_use_time", kind=kind)
    opening = later(app, title, "release_utc")
    assert len(opening) >= 14
    # every day from today, at the time offered on your clock, through the week the clocks are apart (26-31 Oct)
    closing = later(app, title, "due_utc")
    assert {d: clock(m, VIENNA)[-5:] for d, m in opening.items()} == dict.fromkeys(opening, new_start)
    assert {d: clock(m, VIENNA)[-5:] for d, m in closing.items()} == dict.fromkeys(opening, new_end)
    assert [t for t in app.do("meals")["times"] if t["kind"] == kind] == []  # asked once, not again
    with pytest.raises(FieldError, match=f"hasn't learned a different time for {kind}"):
        app.do("meal_use_time", kind=kind)
    assert sum(1 for s in app.table("series") if title in s["template"]) == 2  # split once, not on every answer


def test_a_meal_time_used_before_any_move_is_unchanged(app: App) -> None:
    """The case that worked: no move, the routine on New York's clock from today."""
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("series_add", title="Lunch", preset="Routine", every="day", release_offset_min=450, due_offset_min=630,
           min_min=15, ideal_min=30, max_min=30)  # fmt: skip
    for back in range(1, 8):
        day = date(2026, 10, 19) - timedelta(days=back)
        app.do("meal_log", kind="lunch", start=f"{day}T13:45", end=f"{day}T14:15")
    app.do("meal_use_time", kind="lunch")
    assert {clock(m, TZ)[-5:] for m in later(app, "Lunch", "release_utc").values()} == {"12:30"}
    assert app.do("meals")["times"] == []


# A time you drag or type: a moment, the repeat staying on its own clock (C87)


def test_a_weekly_events_new_time_from_here_on_after_a_move_is_the_moment_you_chose(app: App) -> None:
    app.do("add", title="Lecture", when="fixed", start="2026-10-20T14:00", end="2026-10-20T15:15", every="week")
    move(app, VIENNA)
    first = min(r["id"] for r in app.table("items") if r["title"] == "Lecture")
    # 9pm in Vienna on Tuesday the 20th is 3pm in New York
    app.do("edit", id=first, start="2026-10-20T21:00", end="2026-10-20T22:15", from_date="2026-10-20")
    starts = later(app, "Lecture", "start_utc")
    assert len(starts) >= 2
    assert {clock(m, TZ)[-5:] for m in starts.values()} == {"15:00"}  # 3pm New York every week, as it was 2pm
    assert {clock(m, TZ)[-5:] for m in later(app, "Lecture", "end_utc").values()} == {"16:15"}


def test_a_routines_window_from_here_on_after_a_move_opens_at_the_moment_you_chose(app: App) -> None:
    app.do("series_add", title="Practice", preset="Routine", every="day", release_offset_min=180, due_offset_min=300,
           min_min=30, ideal_min=30, max_min=30)  # 7am to 9am New York  # fmt: skip
    move(app, VIENNA)
    tomorrow = next(r for r in app.table("items") if r["title"] == "Practice" and r["occurrence_date"] == "2026-10-20")
    # 6pm to 8pm in Vienna on the 20th: noon to 2pm in New York
    app.do("edit", id=tomorrow["id"], release="2026-10-20T18:00", due="2026-10-20T20:00", from_date="2026-10-20")
    opening = later(app, "Practice", "release_utc", since="2026-10-20")
    assert len(opening) >= 2
    assert {clock(m, TZ)[-5:] for m in opening.values()} == {"12:00"}
    assert {clock(m, TZ)[-5:] for m in later(app, "Practice", "due_utc", since="2026-10-20").values()} == {"14:00"}


def test_a_new_pattern_with_its_time_after_a_move_is_the_moment_you_chose(app: App) -> None:
    app.do("add", title="Lecture", when="fixed", start="2026-10-20T14:00", end="2026-10-20T15:15", every="week")
    move(app, VIENNA)
    series = next(r["series_id"] for r in app.table("items") if r["title"] == "Lecture")
    # Thursdays from the 22nd at 8pm in Vienna: 2pm in New York
    app.do("series_edit", id=series, every="week", start="2026-10-22T20:00", end="2026-10-22T21:15",
           from_date="2026-10-22")  # fmt: skip
    starts = later(app, "Lecture", "start_utc", since="2026-10-22")
    assert len(starts) >= 2
    assert {clock(m, TZ)[-5:] for m in starts.values()} == {"14:00"}
    assert {date.fromisoformat(d).weekday() for d in starts} == {3}  # Thursdays


def test_a_whole_day_repeat_changed_from_here_on_after_a_move_keeps_its_dates(app: App) -> None:
    """A whole day is yours wherever you are (C70): written on your clock, not the repeat's, or Vienna's midnight is
    6pm the day before in New York, "another day"."""
    app.do("add", title="Day off", when="fixed", start="2026-10-23T00:00", end="2026-10-24T00:00", every="week")
    move(app, VIENNA)
    app.do("materialize")
    fri = next(r for r in app.table("items") if r["title"] == "Day off" and r["occurrence_date"] == "2026-10-30")
    app.do("edit", id=fri["id"], start="2026-10-30T00:00", end="2026-11-01T00:00", from_date="2026-10-30")  # two days
    days = later(app, "Day off", "start_utc", since="2026-10-30")
    assert len(days) >= 2
    assert {clock(m, VIENNA)[-5:] for m in days.values()} == {"00:00"}
    ends = later(app, "Day off", "end_utc", since="2026-10-30")
    assert {(parse_utc(ends[d]) - parse_utc(days[d])) // 60 for d in days} == {48}  # minutes in hours: two days
