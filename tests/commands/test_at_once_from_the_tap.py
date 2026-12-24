"""A tap on the phone that reached the Mac within a minute counts from the tap, as a later one does (24 Dec, the user's
answer: "always count from the tap"; it counted from when it came, so a Start tapped at 9:59:50 was a timer from
10:00:40, and the phone's own, from the tap, jumped back). The two clocks can differ a little: a tap never counts from
the future (test_taps_ahead.py), and one that seems from just before what it ends or replaces was made just after it.
Monday 19 October 2026 in New York (UTC-4)."""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from tests.commands.helpers import App, new_app
from tests.commands.test_late_taps import dinners, running, task, timed


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    return app


def day(clock: str) -> str:
    return f"2026-10-19T{clock}"


def test_start_begins_at_the_tap(app: App) -> None:
    essay = task(app, "essay")
    app.at(day("10:01")).do("start", id=essay, at=day("10:00:20"))
    assert running(app) == {essay: "2026-10-19T14:00:20Z"}


def test_a_switch_ends_the_first_and_begins_the_second_at_the_tap(app: App) -> None:
    essay, reading = task(app, "essay"), task(app, "reading")
    app.at(day("09:00")).do("start", id=essay)
    app.at(day("10:01")).do("start", id=reading, at=day("10:00:05"))
    assert timed(app, essay) == [("13:00", "14:00", 60)]
    assert running(app) == {reading: "2026-10-19T14:00:05Z"}


def test_beside_what_youre_on_it_begins_at_the_tap(app: App) -> None:
    laundry, reading = task(app, "laundry"), task(app, "reading")
    app.at(day("09:00")).do("start", id=laundry)
    app.at(day("10:01")).do("start", id=reading, alongside=True, at=day("10:00:05"))
    assert running(app) == {laundry: "2026-10-19T13:00Z", reading: "2026-10-19T14:00:05Z"}


@pytest.mark.parametrize("done", [False, True])
def test_pause_and_done_end_it_at_the_tap(app: App, done: bool) -> None:
    essay = task(app, "essay")
    app.at(day("10:00")).do("start", id=essay)
    app.at(day("10:30")).do("stop", id=essay, at=day("10:29:05"), done=done)
    assert timed(app, essay) == [("14:00", "14:29", 29)]


def test_a_task_ticked_off_is_done_at_the_tap(app: App) -> None:
    essay = task(app, "essay")
    app.at(day("10:00")).do("start", id=essay)
    app.at(day("10:30")).do("done", id=essay, at=day("10:29:05"))
    assert timed(app, essay) == [("14:00", "14:29", 29)]
    assert app.table("completions")[-1]["completed_utc"] == "2026-10-19T14:29Z"


def test_meals_naps_and_sleep_count_from_the_tap(app: App) -> None:
    app.at(day("12:01")).do("meal_start", kind="lunch", at=day("12:00:10"))
    app.at(day("12:30")).do("meal_end", at=day("12:29:10"))
    [meal] = app.table("meals")
    assert (meal["start_utc"], meal["end_utc"]) == ("2026-10-19T16:00Z", "2026-10-19T16:29Z")
    app.at(day("14:01")).do("nap_start", at=day("14:00:10"))
    app.at(day("14:30")).do("nap_end", at=day("14:29:10"))
    [nap] = app.table("naps")
    assert (nap["start_utc"], nap["end_utc"]) == ("2026-10-19T18:00Z", "2026-10-19T18:29Z")
    app.at(day("22:01")).do("sleep_mark", kind="done", at=day("22:00:10"))
    assert app.table("sleep_marks")[-1]["at_utc"] == "2026-10-20T02:00Z"


# The phone's clock a little behind the Mac's: something begun on the Mac, or the tap before this one, can look later
# than the tap that ends it.


@pytest.mark.parametrize("named", [False, True])
def test_a_timer_never_begins_before_the_one_it_replaces_ended(app: App, named: bool) -> None:
    essay, reading = task(app, "essay"), task(app, "reading")
    app.at(day("10:00")).do("start", id=essay)  # on the Mac
    app.do("start", id=reading, at=day("09:59:30"), **({"replaces": essay} if named else {}))
    assert running(app) == {reading: "2026-10-19T14:00:00Z"} and timed(app, essay) == []


def test_nor_before_the_last_of_several(app: App) -> None:
    laundry, essay, reading = task(app, "laundry"), task(app, "essay"), task(app, "reading")
    app.at(day("09:00")).do("start", id=laundry)
    app.at(day("10:00")).do("start", id=essay, alongside=True)
    app.do("start", id=reading, at=day("09:59:20"))
    assert running(app) == {reading: "2026-10-19T14:00:00Z"}
    assert timed(app, laundry) == [("13:00", "13:59", 59)] and timed(app, essay) == []


def test_started_on_both_within_a_minute_is_one_sitting(app: App) -> None:
    essay = task(app, "essay")
    app.at(day("10:00")).do("start", id=essay)
    app.do("start", id=essay, at=day("09:59:30"))
    assert running(app) == {essay: "2026-10-19T13:59:30Z"} and timed(app, essay) == []


def test_what_was_begun_after_a_late_tap_still_goes_on(app: App) -> None:
    essay, reading = task(app, "essay"), task(app, "reading")
    app.at(day("10:00")).do("start", id=essay)
    app.at(day("10:01")).do("start", id=reading, at=day("09:59:30"))  # a minute and a half late
    assert running(app) == {reading: "2026-10-19T13:59:30Z", essay: "2026-10-19T14:00Z"}


def test_a_meal_changed_within_its_minute_is_changed(app: App) -> None:
    app.at(day("12:00")).do("meal_start", kind="snack")
    app.at(day("12:01")).do("meal_start", kind="lunch", at=day("12:00:30"))
    snack, lunch = app.table("meals")
    assert snack["end_utc"] == lunch["start_utc"] == "2026-10-19T16:01Z"


@pytest.mark.parametrize("tapped", ["11:59:40", "12:00:20"])
def test_a_meal_or_a_nap_ended_within_its_minute_ends(app: App, tapped: str) -> None:
    app.at(day("12:00")).do("meal_start", kind="snack")
    app.do("nap_start")
    app.at(day("12:01") if tapped > "12" else day("12:00"))
    app.do("meal_end", at=day(tapped))
    app.do("nap_end", at=day(tapped))
    assert [r["end_utc"] for r in (*app.table("meals"), *app.table("naps"))] == ["2026-10-19T16:01Z"] * 2


def test_going_to_bed_ends_a_nap_begun_the_same_minute(app: App) -> None:
    app.at(day("22:00")).do("nap_start")
    app.at(day("22:01")).do("sleep_mark", kind="bed", at=day("22:00:40"))
    assert app.table("naps")[-1]["end_utc"] == "2026-10-20T02:01Z"
    assert app.table("sleep_marks")[-1]["at_utc"] == "2026-10-20T02:00Z"


def test_an_end_well_before_the_start_is_still_refused(app: App) -> None:
    app.at(day("12:10")).do("meal_start", kind="lunch")
    app.do("nap_start")
    with pytest.raises(FieldError, match="before you started"):
        app.at(day("12:20")).do("meal_end", at=day("12:05:00"))
    with pytest.raises(FieldError, match="before you lay down"):
        app.do("nap_end", at=day("12:05:00"))
    with pytest.raises(FieldError, match="you're eating lunch since then"):
        app.do("meal_start", kind="snack", at=day("12:05:00"))


def test_yesterdays_dinner_tapped_now_is_still_over(app: App) -> None:
    """Only a tap from then says you ate it (test_late_taps.py): one that came at once is today's."""
    ids = dinners(app)
    app.at("2026-10-20T08:00").do("close_day")
    with pytest.raises(FieldError, match="isn't something to work on now"):
        app.do("start", id=ids["2026-10-19"], at="2026-10-20T07:59:40")
    assert app.table("meals") == []
