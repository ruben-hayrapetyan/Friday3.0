"""What's on now and next, said as the Plan page has it (23 Dec, the audit): a class a break pauses was "on now" in the
Now bar while the plan drew it paused; a free event you work through hid everything planned before it ended; and the
time left of what you're timing never went down. Monday 2026-10-19, New York."""

from pathlib import Path

import pytest

from friday.planner.service import replan
from tests.commands.helpers import App, new_app

WED = "2026-10-21"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def event(app: App, title: str, start: str, end: str, **more) -> int:
    return app.do("add", title=title, when="fixed", start=start, end=end, **more)["item"]["id"]


def pinned(app: App, title: str, start: str, end: str, minutes: int) -> int:
    item = app.do("add", title=title, duration_min=minutes, due="2026-10-23T17:00")["item"]["id"]
    app.do("pin", id=item, start=start, end=end, kind="locked")
    return item


# A break


def test_a_class_a_break_pauses_is_neither_on_now_nor_next(app: App) -> None:
    app.do("add", title="CS 2110", when="fixed", start=f"{WED}T10:00", end=f"{WED}T11:00", every="wed")
    app.do("vacation_add", name="Fall break", start=WED, end=WED)
    dentist = event(app, "Dentist", f"{WED}T15:00", f"{WED}T16:00")  # a one-off stays
    app.at(f"{WED}T09:30")
    replan(app.conn, app.now_utc)
    [held] = [f for f in app.do("plan", start=f"{WED}T04:00", end=f"{WED}T23:59")["fixed"] if f["title"] == "CS 2110"]
    assert held["left_out"] == "paused"
    for at in ("09:30", "10:30"):
        now = app.at(f"{WED}T{at}").do("now")
        assert now["current"] is None and now["current_source"] == "free"
        assert now["next"]["item_id"] == dentist and now["free_until"] == f"{WED}T15:00"
    now = app.at(f"{WED}T15:30").do("now")
    assert now["current"]["item_id"] == dentist


def test_a_timer_on_a_break_isnt_stopped_by_a_class_it_pauses(app: App) -> None:
    app.do("add", title="CS 2110", when="fixed", start=f"{WED}T10:00", end=f"{WED}T11:00", every="wed")
    app.do("vacation_add", name="Fall break", start=WED, end=WED)
    essay = app.do("add", title="Essay", duration_min=120)["item"]["id"]
    app.at(f"{WED}T09:30").do("start", id=essay)
    assert app.do("now")["current"]["end"] == f"{WED}T11:30"


# An event marked free, worked through


def test_during_a_free_event_the_next_thing_planned_is_next_and_your_time_is_free(app: App) -> None:
    fair = event(app, "Career fair", "2026-10-20T09:00", "2026-10-20T17:00", free=True)
    essay = pinned(app, "Essay", "2026-10-20T11:00", "2026-10-20T12:00", 60)
    seminar = event(app, "Seminar", "2026-10-20T13:00", "2026-10-20T14:00")
    pinned(app, "Reading", "2026-10-20T18:00", "2026-10-20T19:00", 60)
    app.at("2026-10-20T09:30")
    replan(app.conn, app.now_utc)
    now = app.do("now")
    assert now["current"]["item_id"] == fair  # still shown: nothing else is on
    assert (now["next"]["item_id"], now["next"]["start"]) == (essay, "2026-10-20T11:00")
    assert (now["gap_minutes"], now["free_until"]) == (90, "2026-10-20T11:00")
    now = app.at("2026-10-20T12:15").do("now")
    assert (now["next"]["item_id"], now["free_until"]) == (seminar, "2026-10-20T13:00")


def test_an_event_that_takes_your_time_still_ends_before_whats_next(app: App) -> None:
    lab = event(app, "Lab", "2026-10-20T09:00", "2026-10-20T12:00")
    essay = pinned(app, "Essay", "2026-10-20T12:00", "2026-10-20T13:00", 60)
    app.at("2026-10-20T09:30")
    replan(app.conn, app.now_utc)
    now = app.do("now")
    assert (now["current"]["item_id"], now["next"]["item_id"]) == (lab, essay)
    assert now["gap_minutes"] == 0 and now["free_until"] is None


# What you're timing


def test_the_time_left_of_what_youre_timing_goes_down_and_runs_out(app: App) -> None:
    """Not planned for now, an hour long: 60 minutes left at 9:00, 10 at 9:50, none at 10:30 (it read "1 h left" at
    each, over a line saying "30m over")."""
    pinned(app, "Math", "2026-10-19T13:00", "2026-10-19T14:00", 60)
    essay = pinned(app, "Essay", "2026-10-20T10:00", "2026-10-20T11:00", 60)
    replan(app.conn, app.now_utc)
    app.do("start", id=essay)
    for at, end in (("09:00", "10:00"), ("09:20", "10:00"), ("09:50", "10:00"), ("10:30", "10:30"), ("11:30", "11:30")):
        now = app.at(f"2026-10-19T{at}").do("now")
        assert (now["current"]["item_id"], now["current"]["end"]) == (essay, f"2026-10-19T{end}"), at
        assert now["next"]["title"] == "Math", at


def test_what_you_did_of_it_before_counts_and_a_class_still_stops_it(app: App) -> None:
    essay = app.do("add", title="Essay", duration_min=120)["item"]["id"]
    app.do("start", id=essay)
    app.at("2026-10-19T09:45").do("stop")
    app.at("2026-10-19T12:00").do("start", id=essay)
    app.at("2026-10-19T12:15")
    assert app.do("now")["current"]["end"] == "2026-10-19T13:15"  # 45 min before, 15 now: an hour left
    event(app, "Class", "2026-10-19T12:45", "2026-10-19T14:00")
    assert app.do("now")["current"]["end"] == "2026-10-19T12:45"


def test_an_event_you_work_through_doesnt_stop_what_youre_timing(app: App) -> None:
    """25 Dec, seen on the phone: what you time was said to end at the start of a fair you'd told Friday you work
    through. Going to it after all, or a hidden calendar's you count as busy, still stops it."""
    essay = app.do("add", title="Essay", duration_min=120)["item"]["id"]
    fair = event(app, "Career fair", "2026-10-19T10:00", "2026-10-19T17:00", free=True)
    app.at("2026-10-19T09:00").do("start", id=essay)
    assert app.do("now")["current"]["end"] == "2026-10-19T11:00"
    event(app, "Class", "2026-10-19T10:30", "2026-10-19T11:30")
    assert app.do("now")["current"]["end"] == "2026-10-19T10:30"
    app.do("edit", id=fair, free=False)
    assert app.do("now")["current"]["end"] == "2026-10-19T10:00"


def test_what_fits_the_gap_says_how_much_of_it_a_goal_or_a_side_project_would_take(app: App) -> None:
    """The command line's "Fits this gap" said 0 minutes for a goal: only a fixed length was looked at."""
    app.do("series_add", title="Guitar", preset="Goal", amount="target", target_min=240, every="week")
    app.do("add", title="Email", duration_min=30)
    event(app, "Lab", "2026-10-19T11:00", "2026-10-19T23:00")
    app.do("settings_set", key="executor", value={"swap_count": 5})
    replan(app.conn, app.now_utc)
    app.conn.execute("DELETE FROM blocks")  # an open gap until the lab, whatever the plan put there
    now = app.do("now")
    fits = {f["title"]: f["minutes"] for f in now["fits"]}
    assert now["gap_minutes"] == 120 and fits["Email"] == 30 and 0 < fits["Guitar"] <= 120


# 24 Dec, the audit: the Now bar and the Linux tray against the Plan page and the phone, once more.


def test_a_block_started_and_paused_is_one_block_on_now_as_in_the_plan(app: App) -> None:
    """Start at 9:02 and Pause at 9:20 inside Essay's 9 to 11am: the bar said "Now 9am to 9:30am, then Essay 9:30am"."""
    essay = app.do("add", title="Essay", duration_min=120, due="2026-10-19T13:00")["item"]["id"]
    lab = app.do("add", title="Lab", duration_min=60, due="2026-10-19T17:00", after=[essay])["item"]["id"]
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T09:02").do("start", id=essay)
    app.at("2026-10-19T09:20").do("stop", id=essay)
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T09:21")
    shown = [b for b in app.do("plan")["blocks"] if b["end"] > "2026-10-19T09:21"]
    now = app.do("now")
    assert (now["current"]["item_id"], now["current"]["end"]) == (essay, shown[0]["end"]) and shown[0][
        "end"
    ] > "2026-10-19T11"
    assert (now["next"]["item_id"], now["next"]["start"], now["then_same"]) == (lab, shown[1]["start"], False)
    details = [b for b in app.do("item", id=essay)["blocks"] if b["end"] > "2026-10-19T09:21"]
    assert [b["end"] for b in details] == [shown[0]["end"]]
    app.do("start", id=essay)  # gone on with: the same block still
    assert app.do("now")["current"]["end"] == shown[0]["end"]


def test_a_sitting_with_one_part_locked_is_one_block_on_now(app: App) -> None:
    essay = app.do("add", title="Essay", duration_min=120, due="2026-10-19T11:15")["item"]["id"]
    app.do("pin", id=essay, start="2026-10-19T09:00", end="2026-10-19T10:00", kind="locked")
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T09:20")
    assert app.do("plan")["blocks"][-1]["end"] == "2026-10-19T11:00"
    now = app.do("now")
    assert (now["current"]["item_id"], now["current"]["end"], now["next"]) == (essay, "2026-10-19T11:00", None)


def test_timing_something_not_planned_now_what_comes_next_is_the_next_thing_planned(app: App) -> None:
    """Essay (3 h, Wednesday's) begun at 9am: the bar said "then Reading 2pm" and walked past Lab report at 10."""
    essay = pinned(app, "Essay", "2026-10-21T10:00", "2026-10-21T13:00", 180)
    lab = pinned(app, "Lab report", "2026-10-19T10:00", "2026-10-19T11:00", 60)
    pinned(app, "Reading", "2026-10-19T14:00", "2026-10-19T15:00", 60)
    replan(app.conn, app.now_utc)
    app.do("start", id=essay)
    for at in ("09:05", "09:45"):
        now = app.at(f"2026-10-19T{at}").do("now")
        assert (now["next"]["item_id"], now["next"]["start"]) == (lab, "2026-10-19T10:00"), at
        assert now["current"]["end"] == "2026-10-19T12:00" and not now["then_same"], at  # all that's left of it


def test_timing_what_is_planned_for_later_today_names_what_comes_before_it(app: App) -> None:
    """Essay's own block at 3pm, Lab report at 10am: "then nothing else today", 40 minutes before Lab report."""
    essay = pinned(app, "Essay", "2026-10-19T15:00", "2026-10-19T18:00", 180)
    lab = pinned(app, "Lab report", "2026-10-19T10:00", "2026-10-19T11:00", 60)
    replan(app.conn, app.now_utc)
    app.do("start", id=essay)
    now = app.at("2026-10-19T09:20").do("now")
    assert (now["next"]["item_id"], now["then_same"]) == (lab, False)


def test_an_event_that_begins_during_another_is_next(app: App) -> None:
    """Lecture 1 to 3pm, Advisor meeting at 2: the bar said "then Club 5pm" until the lecture was over."""
    event(app, "Lecture", "2026-10-19T13:00", "2026-10-19T15:00")
    advisor = event(app, "Advisor meeting", "2026-10-19T14:00", "2026-10-19T16:00")
    club = event(app, "Club", "2026-10-19T17:00", "2026-10-19T18:00")
    replan(app.conn, app.now_utc)
    now = app.at("2026-10-19T13:20").do("now")
    assert (now["current"]["title"], now["next"]["item_id"]) == ("Lecture", advisor)
    now = app.at("2026-10-19T14:10").do("now")  # both on: the one begun first is shown, and what comes after is next
    assert (now["current"]["title"], now["next"]["item_id"]) == ("Lecture", club)


def test_an_event_during_what_youre_timing_is_next(app: App) -> None:
    essay = pinned(app, "Essay", "2026-10-19T09:00", "2026-10-19T12:00", 180)
    replan(app.conn, app.now_utc)
    call = event(app, "Call", "2026-10-19T10:30", "2026-10-19T11:00")
    app.do("start", id=essay)
    assert app.at("2026-10-19T09:10").do("now")["next"]["item_id"] == call


def test_an_event_days_away_comes_before_work_planned_after_it(app: App) -> None:
    """Friday 6pm, Brunch on Sunday, Essay on Monday: the bar said "Free until Mon 9am, then Essay", as events were
    read for a day only and work for as far as the plan goes."""
    app.at("2026-10-23T18:00")
    brunch = event(app, "Brunch", "2026-10-25T10:00", "2026-10-25T12:00")
    replan(app.conn, app.now_utc)
    now = app.do("now")  # with no work at all
    assert (now["next"]["item_id"], now["free_until"]) == (brunch, "2026-10-25T10:00")
    item = app.do("add", title="Essay", duration_min=60, due="2026-10-27T17:00")["item"]["id"]
    app.do("pin", id=item, start="2026-10-26T09:00", end="2026-10-26T10:00", kind="locked")
    replan(app.conn, app.now_utc)
    now = app.do("now")
    assert (now["next"]["item_id"], now["free_until"]) == (brunch, "2026-10-25T10:00")
    app.do("edit", id=brunch, free=True, blocks_time=False)  # worked through: your free time goes on to the essay
    assert app.do("now")["next"]["item_id"] == item


def hide_office_hours(app: App, count: bool) -> None:
    categories = app.do("settings")["categories"]
    categories["filter"] = {"label": "Office hours", "pattern": "office hours"}
    app.do("settings_set", key="categories", value=categories)
    app.do("settings_set", key="busy", value=app.do("settings")["busy"] | {"count_filtered": count})


@pytest.mark.parametrize("count", [False, True])
def test_an_event_your_filter_hides_is_never_named(app: App, count: bool) -> None:
    """Filtered out in Settings, office hours aren't drawn on the Plan page, and the bar had them "on now". Counted as
    busy all the same, they end your free time unnamed, as a hidden calendar's events do."""
    hide_office_hours(app, count)
    event(app, "CS 2112 Office Hours", "2026-10-19T10:00", "2026-10-19T12:00")
    event(app, "MATH Office Hours", "2026-10-19T13:00", "2026-10-19T14:00")
    lab = event(app, "Lab", "2026-10-19T15:00", "2026-10-19T16:00")
    replan(app.conn, app.now_utc)
    now = app.at("2026-10-19T10:30").do("now")
    assert (now["current"], now["current_source"]) == (None, "free")
    assert now["next"]["item_id"] == lab
    assert now["free_until"] == (None if count else "2026-10-19T15:00")
    assert app.at("2026-10-19T12:30").do("now")["free_until"] == f"2026-10-19T{13 if count else 15}:00"
