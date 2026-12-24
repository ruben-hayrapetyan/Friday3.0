"""What the phone sends while the Mac sleeps is as of when you tapped it, not when the Mac opened (23 Dec, the audit).
"Call mom tomorrow 3pm" typed on Monday evening was put on Wednesday when the Mac opened on Tuesday; a to-do ticked off
on Monday at 9pm was done on Tuesday at 8am, late for its due, and a timer on it had run all night. `add` and `done`
take `at`, the tap's local time to the second, as Start, Stop and the meals' taps do (test_start_at_the_tap.py), and
however long ago: a Mac shut for a weekend. And every change's times are read in the zone the phone was showing them
in. A scratch Friday on Monday 19 October 2026, 9am, New York."""

from pathlib import Path

import pytest

from friday.commands.registry import PHONE
from friday.core.items import FieldError
from tests.commands.helpers import App, new_app

EVENING = "2026-10-19T21:00:20"  # tapped on Monday at 9pm
MORNING = "2026-10-20T08:00"  # the Mac opened on Tuesday
AT_9PM = "2026-10-20T01:00Z"


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)
    app.actor = PHONE
    return app


def todo(app: App, title: str = "Essay", **given: object) -> int:
    actor, app.actor = app.actor, "you"
    made = app.do("add", title=title, **({"duration_min": 120} | given))["item"]["id"]
    app.actor = actor
    return made


def finished(app: App, item_id: int) -> str | None:
    return next(r["completed_utc"] for r in app.table("items") if r["id"] == item_id)


def timed(app: App, item_id: int) -> list[int]:
    return [r["minutes"] for r in app.table("progress") if r["item_id"] == item_id and r["source"] == "timer"]


# add: its words are read from when they were typed


@pytest.mark.parametrize(("words", "field", "means"), [
    ("Call mom tomorrow 3pm", "start", "2026-10-20T15:00"),  # Tuesday, not Wednesday
    ("Essay due tomorrow ~2h", "due", "2026-10-20T23:59"),
    ("Movie 9:30pm", "start", "2026-10-19T21:30"),  # Monday's, gone by now: not tonight's
    ("Lab report due wed ~2h", "due", "2026-10-21T23:59"),
])  # fmt: skip
def test_words_typed_with_the_mac_shut_are_read_from_when_they_were_typed(
    app: App, words: str, field: str, means: str
) -> None:
    app.at(MORNING)
    assert app.do("add", text=words, at=EVENING)["item"][field] == means


def test_a_repeats_words_too(app: App) -> None:
    app.at(MORNING)
    app.do("add", text="Water plants every other day", at=EVENING)  # Monday, Wednesday, Friday: not Tuesday
    days = [r["occurrence_date"] for r in app.table("items") if r["title"] == "Water plants"]
    assert days[:3] == ["2026-10-19", "2026-10-21", "2026-10-23"]


def test_words_typed_days_ago_are_never_refused(app: App) -> None:
    app.at("2026-10-26T08:00")  # shut for a week
    assert app.do("add", text="Call mom fri 3pm", at=EVENING)["item"]["start"] == "2026-10-23T15:00"


def test_words_typed_just_now_or_seeming_later_than_now_are_read_from_now(app: App) -> None:
    app.at("2026-10-19T23:59")
    ahead = app.do("add", text="Call mom tomorrow 3pm", at="2026-10-20T00:00:30")  # the phone's clock runs ahead
    assert ahead["item"]["start"] == "2026-10-20T15:00"
    without = app.do("add", text="Call dad tomorrow 3pm")  # an older phone says no time: from now, as before
    assert without["item"]["start"] == "2026-10-20T15:00"
    # typed ten seconds before midnight, there just after it: still the day it was typed
    app.at("2026-10-20T00:00")
    assert app.do("add", text="Gym tomorrow 5pm", at="2026-10-19T23:59:50")["item"]["start"] == "2026-10-20T17:00"


@pytest.mark.parametrize("verb", ["add", "done"])
def test_a_time_it_cant_read_is_said(app: App, verb: str) -> None:
    given = {"text": "Call mom"} if verb == "add" else {"id": todo(app)}
    with pytest.raises(FieldError, match="(isn't|is not) a time like"):
        app.do(verb, at="last night", **given)


# done: finished at the tap


def test_a_todo_ticked_off_with_the_mac_shut_is_done_when_you_ticked_it(app: App) -> None:
    essay = todo(app, due="2026-10-19T23:59")
    app.at("2026-10-19T20:00")
    app.do("start", id=essay)
    app.at(MORNING)
    app.do("done", id=essay, at=EVENING)
    assert finished(app, essay) == AT_9PM  # in time for its due, and in Monday's done
    assert [r["completed_utc"] for r in app.table("completions")] == [AT_9PM]
    assert timed(app, essay) == [60] and app.table("timer") == []  # the evening's hour, not the night
    assert app.do("phone_snapshot")["done_today"] == []


def test_a_projects_steps_and_a_steps_project_are_done_then_too(app: App) -> None:
    thesis = todo(app, "Thesis", preset="Project")
    draft, defend = todo(app, "Draft", parent_id=thesis), todo(app, "Defend", parent_id=thesis)
    app.at("2026-10-19T20:00")
    app.do("start", id=draft)
    app.at(MORNING)
    app.do("done", id=thesis, at=EVENING)
    assert {finished(app, i) for i in (thesis, draft, defend)} == {AT_9PM}
    assert timed(app, draft) == [60]
    party = todo(app, "Party", preset="Project")
    cake = todo(app, "Cake", parent_id=party)
    for step in [r["id"] for r in app.table("items") if r["parent_id"] == party and r["id"] != cake]:
        app.do("done", id=step, at=EVENING)
    app.do("done", id=cake, at=EVENING)  # its last step
    assert (finished(app, cake), finished(app, party)) == (AT_9PM, AT_9PM)


def test_stop_and_done_is_done_at_the_tap(app: App) -> None:
    essay = todo(app)
    app.at("2026-10-19T20:00")
    app.do("start", id=essay)
    app.at(MORNING)
    app.do("stop", id=essay, done=True, at=EVENING)
    assert (timed(app, essay), finished(app, essay)) == ([60], AT_9PM)


def test_a_done_from_days_ago_is_taken(app: App) -> None:
    essay = todo(app)
    app.at("2026-10-19T20:00")
    app.do("start", id=essay)
    app.at("2026-10-26T08:00")  # shut for a week
    app.do("done", id=essay, at=EVENING)
    assert (timed(app, essay), finished(app, essay)) == ([60], AT_9PM)


def test_a_done_that_came_at_once_is_from_its_tap_and_one_that_seems_ahead_is_now(app: App) -> None:
    first, second, third = todo(app), todo(app, "Lab report"), todo(app, "Reading")
    app.at("2026-10-19T10:00")
    app.do("done", id=first, at="2026-10-19T09:59:45")
    app.do("done", id=second, at="2026-10-19T10:03:00")
    app.do("done", id=third)
    assert finished(app, first) == "2026-10-19T13:59Z"  # 24 Dec, the user's answer: always from the tap
    assert finished(app, second) == finished(app, third) == "2026-10-19T14:00Z"


def test_a_timer_begun_after_the_tap_ends_now(app: App) -> None:
    """Ticked off on the phone at 9pm, begun on the Mac at 7:30am before the phone's change was there."""
    essay = todo(app)
    app.at("2026-10-20T07:30")
    app.do("start", id=essay)
    app.at(MORNING)
    app.do("done", id=essay, at=EVENING)
    assert (timed(app, essay), finished(app, essay), app.table("timer")) == ([30], AT_9PM, [])


@pytest.mark.parametrize("ending", ["done", "stop"])
def test_begun_and_ended_within_one_minute_counts_nothing_not_the_night(app: App, ending: str) -> None:
    essay = todo(app)
    app.at(MORNING)
    app.do("start", id=essay, at="2026-10-19T21:00:05")
    app.do(ending, id=essay, at="2026-10-19T21:00:40")
    assert timed(app, essay) == [] and app.table("timer") == []


# the zone the phone's times are in: its snapshot's, whatever the Mac's is by then


def test_a_change_made_before_the_zone_moved_is_read_where_it_was_made(app: App) -> None:
    essay = todo(app)
    app.actor = "you"
    lunch = app.do("add", title="Lunch with Ana", start="2026-10-21T12:00", end="2026-10-21T13:00")["item"]["id"]
    app.at("2026-10-19T20:20")
    moved(app)
    app.actor = PHONE
    # tapped at 8:10pm New York time, on the plane
    app.full("start", payload={"id": essay, "at": "2026-10-19T20:10:00"}, zone="America/New_York")
    assert app.table("timer")[0]["start_utc"] == "2026-10-20T00:10:00Z"
    app.full("edit", payload={"id": lunch, "start": "2026-10-21T14:00", "end": "2026-10-21T15:00"},
             zone="America/New_York")  # fmt: skip
    kept = next(r for r in app.table("items") if r["id"] == lunch)
    assert (kept["start_utc"], kept["end_utc"]) == ("2026-10-21T18:00Z", "2026-10-21T19:00Z")
    typed = app.full("add", payload={"text": "Call mom tomorrow 3pm", "at": "2026-10-19T20:10:00"},
                     zone="America/New_York").result  # fmt: skip
    assert typed["item"]["start"] == "2026-10-20T15:00"  # said back on the phone's clock
    assert app.do("item", id=typed["item"]["id"])["item"]["start"] == "2026-10-20T21:00"  # the same moment in Vienna


def test_only_that_change_is(app: App) -> None:
    app.actor = "you"
    moved(app)
    app.actor = PHONE
    app.full("add", payload={"title": "A", "start": "2026-10-21T12:00", "end": "2026-10-21T13:00"},
             zone="America/New_York")  # fmt: skip
    after = app.do("add", title="B", start="2026-10-21T12:00", end="2026-10-21T13:00")["item"]["id"]
    assert next(r["start_utc"] for r in app.table("items") if r["id"] == after) == "2026-10-21T10:00Z"
    assert app.do("settings")["time"]["timezone"] == "Europe/Vienna"


def moved(app: App) -> None:
    app.do("settings_set", key="time", value={"timezone": "Europe/Vienna", "horizon_days": 7})


def test_a_done_after_the_timer_was_stopped_elsewhere_is_done_at_its_tap_too(app: App) -> None:
    """Two of the audit's fixes together: stopped on the Mac at 8:30pm, "Done" tapped on the phone at 9pm."""
    essay = todo(app)
    app.at("2026-10-19T20:00")
    app.do("start", id=essay)
    app.at("2026-10-19T20:30")
    app.do("stop", id=essay)
    app.at(MORNING)
    app.do("stop", id=essay, done=True, at=EVENING)
    assert (timed(app, essay), finished(app, essay)) == ([30], AT_9PM)
