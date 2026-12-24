"""Taps on the phone that reach Friday late: the Mac asleep, iCloud slow (23 Dec, the audit). Each says when it was
made, and everything it does is as of then: a switch ended the first task only when the Mac woke, so the hours between
were counted twice; a Start taken back within its minute was refused and the timer went on; a weekend's taps were all
thrown away as "more than a day ago"; Done on a timer the Mac had stopped did nothing. And a tap says no time zone: it's
read on the clock it was made by. Monday 19 October 2026, 9am in New York."""

from pathlib import Path

import pytest

from friday.commands.timer import MAX_AT_ONCE
from friday.core.items import FieldError
from friday.core.time import parse_local, to_utc
from friday.planner.service import replan
from friday.planner.store import kv_get
from tests.commands.helpers import App, new_app

LA = "America/Los_Angeles"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def task(app: App, title: str) -> int:
    return app.do("add", title=title, duration_min=300)["item"]["id"]


def timed(app: App, item: int) -> list[tuple[str, str, int]]:
    """An item's timed sittings: from, to (UTC, today's hours) and minutes."""
    found = [r for r in app.table("progress") if r["item_id"] == item and r["source"] == "timer"]
    return [(r["start_utc"][11:16], r["end_utc"][11:16], r["minutes"]) for r in found]


def running(app: App) -> dict[int, str]:
    return {t["item_id"]: t["start_utc"] for t in app.table("timer")}


# A switch: Start on something else


def test_a_switch_that_came_late_ends_the_first_task_at_the_tap(app: App) -> None:
    essay, reading = task(app, "essay"), task(app, "reading")
    app.at("2026-10-19T13:00").do("start", id=essay)
    app.at("2026-10-19T17:00").do("start", id=reading, at="2026-10-19T14:00:05")
    assert timed(app, essay) == [("17:00", "18:00", 60)]
    assert running(app) == {reading: "2026-10-19T18:00:05Z"}
    app.do("stop")
    assert sum(m for i in (essay, reading) for _, _, m in timed(app, i)) == 240  # four hours passed, four counted


def test_several_at_once_all_end_at_the_tap(app: App) -> None:
    laundry, essay, reading = task(app, "laundry"), task(app, "essay"), task(app, "reading")
    app.do("start", id=laundry)
    app.at("2026-10-19T09:30").do("start", id=essay, alongside=True)
    app.at("2026-10-19T12:00").do("start", id=reading, at="2026-10-19T10:00:00")
    assert (timed(app, laundry)[0][2], timed(app, essay)[0][2]) == (60, 30)
    assert list(running(app)) == [reading]


def test_in_place_of_one_only_that_one_ends_and_at_the_tap(app: App) -> None:
    # 23 Dec, two of the audit's fixes put together: which one stops, and when
    laundry, essay, reading = task(app, "laundry"), task(app, "essay"), task(app, "reading")
    app.do("start", id=laundry)
    app.at("2026-10-19T09:30").do("start", id=essay, alongside=True)
    app.at("2026-10-19T12:00").do("start", id=reading, replaces=essay, at="2026-10-19T10:00:00")
    assert timed(app, essay) == [("13:30", "14:00", 30)] and timed(app, laundry) == []
    assert running(app).keys() == {laundry, reading}


def test_the_same_task_started_again_late_counts_each_minute_once(app: App) -> None:
    essay = task(app, "essay")
    app.do("start", id=essay)
    app.at("2026-10-19T12:00").do("start", id=essay, at="2026-10-19T10:00:05")
    app.at("2026-10-19T12:30").do("stop")
    assert sum(m for _, _, m in timed(app, essay)) == 210  # 9 to 12:30


def test_a_switch_in_the_minute_the_other_began_counts_nothing_for_it(app: App) -> None:
    essay, reading = task(app, "essay"), task(app, "reading")
    app.at("2026-10-19T09:10").do("start", id=essay, at="2026-10-19T09:05:10")
    app.do("start", id=reading, at="2026-10-19T09:05:40")
    assert timed(app, essay) == [] and list(running(app)) == [reading]


def test_what_was_started_after_the_tap_goes_on(app: App) -> None:
    """On the Mac meanwhile: it's what you turned to next, so an older tap doesn't end it, nor is it refused."""
    essay, reading, email = task(app, "essay"), task(app, "reading"), task(app, "email")
    app.do("start", id=essay)
    app.at("2026-10-19T11:00").do("start", id=email)  # the Mac: the essay stops at 11
    out = app.at("2026-10-19T12:00").do("start", id=reading, at="2026-10-19T10:00:05")
    assert out["message"] == "Timing reading, alongside email"
    assert running(app) == {email: "2026-10-19T15:00Z", reading: "2026-10-19T14:00:05Z"}
    app.do("stop", id=reading, at="2026-10-19T10:30:05")  # and its Stop, tapped before the email too
    app.at("2026-10-19T12:30").do("stop")
    assert (timed(app, reading)[0][2], timed(app, email)[0][2]) == (30, 90)


def test_the_task_started_again_on_the_mac_since_is_one_sitting_from_the_tap(app: App) -> None:
    essay = task(app, "essay")
    app.at("2026-10-19T10:30").do("start", id=essay)
    app.at("2026-10-19T11:00").do("start", id=essay, at="2026-10-19T10:00:05")
    app.do("stop")
    assert timed(app, essay) == [("14:00", "15:00", 60)]


def test_too_many_going_on_is_refused_before_anything_is_stopped(app: App) -> None:
    ids = [task(app, f"t{n}") for n in range(MAX_AT_ONCE + 1)]
    app.at("2026-10-19T11:00").do("start", id=ids[0])
    for item in ids[1:MAX_AT_ONCE]:
        app.do("start", id=item, alongside=True)
    with pytest.raises(FieldError, match="stop one first"):
        app.at("2026-10-19T12:00").do("start", id=ids[MAX_AT_ONCE], at="2026-10-19T10:00:05")
    assert len(running(app)) == MAX_AT_ONCE and app.table("progress") == []


def test_undo_of_a_late_switch_has_the_first_task_going_again(app: App) -> None:
    essay, reading = task(app, "essay"), task(app, "reading")
    app.do("start", id=essay)
    was = running(app)
    app.at("2026-10-19T12:00")
    switched = app.full("start", payload={"id": reading, "at": "2026-10-19T10:00:05"}, provisional=False)
    app.do("undo", command_id=switched.command_id)
    assert running(app) == was and app.table("progress") == []


# Start and Stop within one minute


@pytest.mark.parametrize("done", [False, True])
def test_a_start_taken_back_within_its_minute_stops_with_nothing_counted(app: App, done: bool) -> None:
    essay = task(app, "essay")
    app.at("2026-10-19T13:30").do("start", id=essay, at="2026-10-19T13:05:05")
    out = app.do("stop", id=essay, at="2026-10-19T13:05:40", done=done)
    assert running(app) == {} and timed(app, essay) == []
    assert "35 s, too short to count" in out["message"]
    assert app.do("item", id=essay)["item"]["status"] == ("done" if done else "todo")


def test_a_stop_from_before_this_start_leaves_it_running(app: App) -> None:
    """Paused on the phone, then started again on the Mac before the pause came in: it isn't the one you meant."""
    essay = task(app, "essay")
    app.do("start", id=essay)
    app.at("2026-10-19T10:00").do("stop")
    app.at("2026-10-19T10:30").do("start", id=essay)
    with pytest.raises(FieldError, match="must be after you started, at 10:30am"):
        app.at("2026-10-19T10:45").do("stop", id=essay, at="2026-10-19T09:50:10")
    assert running(app) == {essay: "2026-10-19T14:30Z"} and timed(app, essay) == [("13:00", "14:00", 60)]


def test_a_tapped_sitting_is_as_long_as_it_ran(app: App) -> None:
    essay = task(app, "essay")
    app.at("2026-10-19T11:00").do("start", id=essay, at="2026-10-19T10:00:50")
    assert app.do("stop", at="2026-10-19T10:10:10")["minutes"] == 9  # 9 min 20 s, not the 10 the clock shows
    app.do("start", id=essay, at="2026-10-19T10:20:50")
    assert app.do("stop", at="2026-10-19T10:30")["minutes"] == 10  # a time you chose, to the minute: as said


# Done, on a timer that isn't running any more


def test_done_on_a_timer_stopped_meanwhile_marks_the_task_done(app: App) -> None:
    essay, reading = task(app, "essay"), task(app, "reading")
    app.do("start", id=essay)
    app.at("2026-10-19T10:00").do("stop")
    app.do("start", id=reading)
    out = app.at("2026-10-19T10:02").do("stop", id=essay, done=True, at="2026-10-19T10:01:00")
    assert out["message"] == "Marked essay done" and out["item_id"] == essay
    assert app.do("item", id=essay)["item"]["status"] == "done"
    assert timed(app, essay) == [("13:00", "14:00", 60)] and list(running(app)) == [reading]
    assert app.do("stop", id=essay, done=True)["message"] == "essay is done already"  # tapped twice: no refusal


def test_a_plain_stop_of_it_and_a_done_that_names_nothing_say_so_as_before(app: App) -> None:
    essay = task(app, "essay")
    assert app.do("stop", id=essay)["message"] == f"T{essay} isn't being timed"
    assert app.do("stop", done=True)["message"] == "No timer running"
    assert app.do("item", id=essay)["item"]["status"] == "todo"


# 24 Dec, the audit: a Pause can seem to be from just before its Start: the Pause was refused, and the timer went on
# until you noticed. The Start counted from when it came, up to a minute after its tap; now from its tap (24 Dec, the
# user's answer), it's one begun on the Mac, whose clock can be ahead of the phone's.


@pytest.mark.parametrize("done", [False, True])
def test_a_pause_tapped_before_its_start_came_in_ends_it_with_nothing_counted(app: App, done: bool) -> None:
    essay = task(app, "essay")
    app.at("2026-10-19T10:01").do("start", id=essay)  # on the Mac
    out = app.at("2026-10-19T10:03").do("stop", id=essay, at="2026-10-19T10:00:30", done=done)
    assert running(app) == {} and timed(app, essay) == []
    assert "0 s, too short to count" in out["message"]
    assert app.do("item", id=essay)["item"]["status"] == ("done" if done else "todo")


def test_a_pause_more_than_a_minute_before_it_leaves_it_running(app: App) -> None:
    essay = task(app, "essay")
    app.at("2026-10-19T10:01").do("start", id=essay)
    with pytest.raises(FieldError, match="must be after you started, at 10:01am"):
        app.at("2026-10-19T10:03").do("stop", id=essay, at="2026-10-19T09:59:50")
    assert list(running(app)) == [essay]


# 24 Dec, the audit: Start on a meal's routine is that meal eaten, and its tap's time was thrown away: dinner started
# at 6:10pm with the Mac asleep was "Eating dinner since 8am" the next day, that day's Dinner ticked off by it, and the
# Done eating behind it was refused as before it.


def dinners(app: App) -> dict[str, int]:
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("series_add", title="Dinner", preset="Routine", every="every day", duration_min=60,
           start_date="2026-10-19", release_offset_min=18 * 60, due_offset_min=20 * 60)  # fmt: skip
    return {i["occurrence_date"]: i["id"] for i in app.table("items") if i["title"] == "Dinner"}


def status_of(app: App, item: int) -> str:
    return next(i["status"] for i in app.table("items") if i["id"] == item)


@pytest.mark.parametrize(("arrives", "closed"), [("2026-10-19T19:30", False), ("2026-10-20T08:00", False),
                                                 ("2026-10-20T08:00", True)])  # fmt: skip
def test_dinner_started_late_is_from_the_tap_and_that_days(app: App, arrives: str, closed: bool) -> None:
    ids = dinners(app)
    app.at(arrives)
    if closed:  # the night came first, and skipped Monday's dinner as not eaten
        app.do("close_day")
        assert status_of(app, ids["2026-10-19"]) == "skipped"
    app.actor = "phone"
    out = app.do("start", id=ids["2026-10-19"], at="2026-10-19T18:10:00")
    assert out["message"] == "Eating dinner since 6:10pm" and running(app) == {}
    assert app.do("meal_end", at="2026-10-19T18:40:00")["message"] == "Dinner: 30 min"
    [meal] = app.table("meals")
    assert meal["date"] == "2026-10-19"
    assert (meal["start_utc"], meal["end_utc"]) == ("2026-10-19T22:10Z", "2026-10-19T22:40Z")
    assert status_of(app, ids["2026-10-20"]) == "todo"  # tonight's is still to eat
    assert status_of(app, ids["2026-10-19"]) == "done"


def test_dinner_started_at_a_time_you_say_is_from_then(app: App) -> None:
    ids = dinners(app)
    out = app.at("2026-10-19T19:00").do("start", id=ids["2026-10-19"], at="2026-10-19T18:30")
    assert out["message"] == "Eating dinner since 6:30pm"


def test_a_meal_the_night_skipped_isnt_started_now(app: App) -> None:
    """Only a tap from then says you ate it: pressed today, yesterday's Dinner is over, as before."""
    ids = dinners(app)
    app.at("2026-10-20T08:00").do("close_day")
    with pytest.raises(FieldError, match="isn't something to work on now"):
        app.do("start", id=ids["2026-10-19"])
    assert app.table("meals") == []


# 24 Dec, the audit: a Start that came late was learned as chosen over what was planned when it came, though it was
# started in its own time: four of those, and Friday offered to plan the one kind ahead of the other.


def two_planned(app: App) -> tuple[int, int]:
    essay = app.do("add", title="essay", preset="Assignment", duration_min=60, due="2026-10-19T23:00")["item"]["id"]
    book = app.do("add", title="chapter 4", preset="Reading", duration_min=60, due="2026-10-19T23:00")["item"]["id"]
    app.do("pin", id=essay, start="2026-10-19T10:00", end="2026-10-19T11:00", kind="locked")
    app.do("pin", id=book, start="2026-10-19T15:00", end="2026-10-19T16:00", kind="locked")
    replan(app.conn, app.now_utc)
    return essay, book


def choices(app: App) -> list[dict]:
    return kv_get(app.conn, "order_choices", [], 1)


def test_a_late_start_of_what_was_planned_then_is_no_choice(app: App) -> None:
    essay, _ = two_planned(app)
    app.at("2026-10-19T15:05").do("start", id=essay, at="2026-10-19T10:00:05")
    assert choices(app) == []


def test_a_late_start_of_something_else_is_a_choice_made_at_the_tap(app: App) -> None:
    essay, book = two_planned(app)
    app.at("2026-10-19T15:05").do("start", id=book, at="2026-10-19T10:20:05")
    [chose] = choices(app)
    assert (chose["chose"], chose["over"], chose["at"]) == (book, essay, "2026-10-19T14:20Z")


def test_a_start_now_is_compared_with_whats_planned_now(app: App) -> None:
    essay, book = two_planned(app)
    app.at("2026-10-19T15:05").do("start", id=essay)
    [chose] = choices(app)
    assert (chose["chose"], chose["over"], chose["at"]) == (essay, book, "2026-10-19T19:05Z")


# A Mac shut for days


def test_a_weekends_taps_are_kept_at_their_own_times(app: App) -> None:
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    essay = task(app, "essay")
    app.actor = "phone"
    app.at("2026-10-26T09:00")  # Monday; all of it tapped on Saturday
    app.do("start", id=essay, at="2026-10-24T10:00:05")
    app.do("stop", id=essay, at="2026-10-24T11:30:05")
    app.do("meal_start", kind="lunch", at="2026-10-24T12:15:10")
    app.do("meal_end", at="2026-10-24T12:45:10")
    app.do("nap_start", at="2026-10-24T15:00:20")
    app.do("nap_end", at="2026-10-24T15:30:20")
    app.do("sleep_mark", kind="bed", at="2026-10-24T23:10:00")
    sat = "2026-10-24T"
    [sitting] = [r for r in app.table("progress") if r["source"] == "timer"]
    assert (sitting["start_utc"], sitting["minutes"]) == (f"{sat}14:00Z", 90) and running(app) == {}
    [lunch], [nap], [bed] = app.table("meals"), app.table("naps"), app.table("sleep_marks")
    assert (lunch["start_utc"][:16], lunch["end_utc"][:16]) == (f"{sat}16:15", f"{sat}16:45")
    assert (nap["start_utc"][:16], nap["end_utc"][:16]) == (f"{sat}19:00", f"{sat}19:30")
    assert bed["at_utc"].startswith("2026-10-25T03:10")


def test_a_timer_stopped_on_friday_doesnt_run_until_monday(app: App) -> None:
    essay = task(app, "essay")
    app.at("2026-10-16T17:00").do("start", id=essay)
    app.at("2026-10-19T09:00").do("stop", id=essay, at="2026-10-16T18:00:05", done=True)
    assert timed(app, essay) == [("21:00", "22:00", 60)] and running(app) == {}


def test_a_time_typed_by_hand_is_still_within_the_last_day(app: App) -> None:
    with pytest.raises(FieldError, match="more than a day ago"):
        app.do("start", id=task(app, "essay"), at="2026-10-17T10:00")


def test_work_timed_on_a_day_the_night_closed_isnt_counted_beside_what_it_assumed(app: App) -> None:
    """The Mac wakes, closes the days it slept through, then reads the phone's taps from them."""
    essay = app.do("add", text="essay due 2026-11-20 ~10h")["item"]["id"]
    app.do("pin", id=essay, start="2026-10-19T14:00", end="2026-10-19T16:00", kind="locked")
    replan(app.conn, app.now_utc)
    app.at("2026-10-20T08:00").do("close_day")
    assumed = {r["start_utc"][11:16]: r["minutes"] for r in app.table("progress") if r["source"] == "assumed"}
    assert assumed["18:00"] == 120
    app.do("start", id=essay, at="2026-10-19T14:10:05")
    app.do("stop", id=essay, at="2026-10-19T15:00:05")
    after = {r["start_utc"][11:16]: (r["source"], r["minutes"]) for r in app.table("progress")}
    assert "18:00" not in after and after["18:10"] == ("timer", 50)
    assert {k: m for k, (s, m) in after.items() if s == "assumed"} == {k: m for k, m in assumed.items() if k != "18:00"}


# The clock a tap was made by


def zone(app: App, name: str) -> None:
    app.do("settings_set", key="time", value={"timezone": name, "horizon_days": 7})


def utc(app: App, local: str) -> App:
    app.now_utc = to_utc(parse_local(local), "UTC")
    return app


@pytest.mark.parametrize("command", ["start", "sleep_mark"])
def test_a_tap_from_before_a_move_east_is_read_where_it_was_made(app: App, command: str) -> None:
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    essay = task(app, "essay")
    zone(app, LA)
    utc(app, "2026-10-19T23:00")
    zone(app, "America/New_York")  # the Mac opens in New York and moves Friday first, then reads the tap
    if command == "start":
        app.do("start", id=essay, at="2026-10-19T13:00:05")
        assert running(app) == {essay: "2026-10-19T20:00:05Z"}  # 1pm in Los Angeles
    else:
        app.do("sleep_mark", kind="done", at="2026-10-19T13:00:05")
        assert app.table("sleep_marks")[0]["at_utc"].startswith("2026-10-19T20:00")


def test_a_tap_from_before_a_move_west_is_read_where_it_was_made(app: App) -> None:
    essay = task(app, "essay")
    utc(app, "2026-10-19T19:00")
    zone(app, LA)
    app.do("start", id=essay, at="2026-10-19T13:00:05")  # 1pm in New York; 1pm in Los Angeles is an hour ahead
    assert running(app) == {essay: "2026-10-19T17:00:05Z"}


def test_a_tap_since_the_move_is_on_the_new_clock(app: App) -> None:
    essay = task(app, "essay")
    utc(app, "2026-10-19T19:00")
    zone(app, LA)
    utc(app, "2026-10-19T21:00").do("start", id=essay, at="2026-10-19T13:00:05")
    assert running(app) == {essay: "2026-10-19T20:00:05Z"}


def test_a_phones_clock_a_little_ahead_after_a_move_is_still_now(app: App) -> None:
    essay = task(app, "essay")
    utc(app, "2026-10-19T19:00")
    zone(app, LA)
    utc(app, "2026-10-19T19:30").do("start", id=essay, at="2026-10-19T12:30:40")  # 40 s ahead, not 3 hours ago
    assert running(app) == {essay: "2026-10-19T19:30Z"}


def test_in_the_hour_that_comes_twice_a_tap_is_the_latest_it_can_be(app: App) -> None:
    essay = task(app, "essay")
    utc(app, "2026-11-01T06:30")  # the second 1:30am in New York
    out = app.do("start", id=essay, at="2026-11-01T01:30:10")
    assert out["minutes"] == 0 and running(app)[essay].startswith("2026-11-01T06:30")
    utc(app, "2026-11-01T06:50").do("stop", at="2026-11-01T01:48:00")
    assert timed(app, essay) == [("06:30", "06:48", 18)]


def test_a_tap_from_the_first_time_through_that_hour_is_read_as_it(app: App) -> None:
    essay = task(app, "essay")
    utc(app, "2026-11-01T06:10")  # 1:10am the second time
    app.do("start", id=essay, at="2026-11-01T01:50:00")  # 1:50 hasn't come again yet: the first, 20 minutes ago
    assert running(app) == {essay: "2026-11-01T05:50:00Z"}
