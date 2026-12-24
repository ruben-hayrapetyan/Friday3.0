"""A minute worked is counted once, however Friday heard of it (24 Dec, the audit). Hours logged over a block Friday had
planned were added to the block's own, assumed done, so two hours were four and the rest of the essay left the plan;
the progress bar moved while a task was timed counted the time before it again at Pause; and a Start from the phone
that came after the same work was timed on the Mac counted it twice. A black box first: what the task, the plan, the
calendar and the Review say. Monday 19 October 2026, 9am in New York; blocks placed by locked pins."""

from pathlib import Path

import pytest

from friday.commands.learned import fit_energy
from friday.core.items import FieldError
from friday.core.time import parse_utc
from friday.learn.energy import Seen
from friday.planner.service import replan
from friday.planner.store import load_settings
from tests.commands.helpers import App, new_app
from tests.commands.test_review_gaps import asked, done_min, placed

MON, TUE = "2026-10-19T", "2026-10-20T"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=3)


def essay(app: App, hours: int = 4) -> int:
    """A four-hour essay, planned 9 to 11 today and noon to 2 on Wednesday."""
    item = placed(app, f"essay due wed ~{hours}h", ("09:00", "11:00"))
    app.do("pin", id=item, start="2026-10-21T12:00", end="2026-10-21T14:00", kind="locked")
    replan(app.conn, app.now_utc)
    return item


def ahead(app: App, item: int) -> int:
    """The minutes of it a new plan has from now on."""
    replan(app.conn, app.now_utc)
    plan = max(p["id"] for p in app.table("plans"))
    mine = [b for b in app.table("blocks") if b["plan_id"] == plan and b["item_id"] == item]
    return sum(max(0, parse_utc(b["end_utc"]) - max(app.now_utc, parse_utc(b["start_utc"]))) for b in mine)


def left(app: App, item: int) -> int:
    return app.do("item", id=item)["item"]["remaining_min"]


def state(app: App, item: int, start: str) -> str | None:
    """What the calendar says of a block that has gone by."""
    found = app.do("plan", start=f"{MON}04:00", end=f"{TUE}04:00")["blocks"]
    return next(b["state"] for b in found if b["key"] == f"T{item}@{MON}{start}")


def sources(app: App) -> list[str]:
    return sorted(r["source"] for r in app.table("progress"))


# Hours logged over a planned block


def test_hours_logged_over_their_block_are_the_blocks_and_the_rest_stays_planned(app: App) -> None:
    item = essay(app)
    app.at(f"{MON}11:05").do("log", id=item, start=f"{MON}09:00", end=f"{MON}11:00")
    assert (done_min(app, item), left(app, item)) == (120, 120)
    assert ahead(app, item) == 120  # none: the block was assumed done beside the two hours
    assert asked(app) == []  # nothing to ask: you said when you did it
    app.at(f"{TUE}05:00").do("close_day")
    assert (done_min(app, item), left(app, item)) == (120, 120) and "assumed" not in sources(app)


def test_hours_logged_once_the_night_closed_that_day_take_the_place_of_what_it_assumed(app: App) -> None:
    item = essay(app)
    app.at(f"{TUE}05:00").do("close_day")
    assert done_min(app, item) >= 120 and "assumed" in sources(app)
    before = done_min(app, item)
    app.do("log", id=item, start=f"{MON}09:00", end=f"{MON}10:30")
    assert done_min(app, item) == before - 30  # an hour and a half, not two hours and that


def test_the_calendar_says_done_of_a_block_you_logged_not_nothing(app: App) -> None:
    """A timed block isn't drawn, as its sitting is in its place; logged hours have none, so the block stays."""
    item = essay(app)
    app.at(f"{MON}11:05").do("log", id=item, start=f"{MON}09:00", end=f"{MON}11:00")
    assert state(app, item, "09:00") == "done"


def test_the_calendar_says_timed_of_one_you_timed_as_before(app: App) -> None:
    item = essay(app)
    app.do("start", id=item)
    app.at(f"{MON}10:30").do("stop")
    app.at(f"{MON}11:05")
    assert state(app, item, "09:00") == "timed"


def test_plan_it_again_on_a_block_you_logged_takes_the_hours_back(app: App) -> None:
    """The calendar's "Didn't do it? Plan it again": the hours were logged by mistake."""
    item = essay(app)
    app.at(f"{MON}11:35").do("log", id=item, start=f"{MON}08:30", end=f"{MON}11:30")
    app.do("settle", block_key=f"T{item}@{MON}09:00", status="not_done")
    assert done_min(app, item) == 60  # before and after the block, still yours
    assert state(app, item, "09:00") == "missed"
    app.do("undo", command_id=app.results[-3].command_id)
    assert done_min(app, item) == 180


def test_a_timed_block_still_isnt_the_reviews_to_answer(app: App) -> None:
    item = essay(app)
    app.do("start", id=item)
    app.at(f"{MON}10:30").do("stop")
    with pytest.raises(FieldError, match="no block"):
        app.at(f"{MON}11:05").do("settle", block_key=f"T{item}@{MON}09:00", status="not_done")
    assert done_min(app, item) == 90


def test_a_block_under_other_hours_you_logged_didnt_happen(app: App) -> None:
    """As under other things you timed (5 Nov): you were doing those."""
    item = placed(app, "essay due wed ~4h")
    email = placed(app, "email ~1h", ("09:00", "10:00"))
    replan(app.conn, app.now_utc)
    app.at(f"{MON}10:30").do("log", id=item, start=f"{MON}09:00", end=f"{MON}10:00")
    assert state(app, email, "09:00") == "missed"
    assert left(app, email) == 60 and email not in asked(app)
    assert ahead(app, email) == 60


@pytest.mark.parametrize("timed", [True, False])
def test_i_did_it_on_a_block_under_other_hours_is_taken(app: App, timed: bool) -> None:
    """The calendar offers it on a missed block, and it was refused as no block (24 Dec)."""
    item = placed(app, "essay due wed ~4h")
    email = placed(app, "email ~1h", ("09:00", "10:00"))
    replan(app.conn, app.now_utc)
    if timed:
        app.do("start", id=item)
        app.at(f"{MON}10:00").do("stop")
    else:
        app.at(f"{MON}10:00").do("log", id=item, start=f"{MON}09:00", end=f"{MON}10:00")
    app.do("settle", block_key=f"T{email}@{MON}09:00", status="done")
    assert (state(app, email, "09:00"), done_min(app, email)) == ("done", 60)


def test_hours_logged_over_a_sitting_count_only_whats_new(app: App) -> None:
    item = essay(app)
    app.do("start", id=item)
    app.at(f"{MON}10:00").do("stop")
    app.at(f"{MON}11:30").do("log", id=item, start=f"{MON}08:30", end=f"{MON}11:00")
    assert done_min(app, item) == 150  # half past eight to eleven
    rows = sorted((r["start_utc"][11:16], r["end_utc"][11:16], r["source"]) for r in app.table("progress"))
    assert rows == [("12:30", "13:00", "retro"), ("13:00", "14:00", "timer"), ("14:00", "15:00", "retro")]


def test_the_same_hours_logged_twice_are_refused_in_words(app: App) -> None:
    item = essay(app)
    app.at(f"{MON}11:05").do("log", id=item, start=f"{MON}09:00", end=f"{MON}11:00")
    with pytest.raises(FieldError, match="you already recorded that time"):
        app.do("log", id=item, start=f"{MON}09:30", end=f"{MON}10:30")
    assert done_min(app, item) == 120


@pytest.mark.parametrize(("answer", "total"), [("done", 120), ("not_done", 120), ("partial", 120)])
def test_hours_logged_over_a_block_you_answered_for_count_once(app: App, answer: str, total: int) -> None:
    item = essay(app)
    app.at(f"{MON}11:05").do("settle", block_key=f"T{item}@{MON}09:00", status=answer, share=0.5)
    if answer == "done":
        with pytest.raises(FieldError, match="you already recorded that time"):
            app.do("log", id=item, start=f"{MON}09:00", end=f"{MON}11:00")
    else:
        app.do("log", id=item, start=f"{MON}09:00", end=f"{MON}11:00")
    assert done_min(app, item) == total


def test_hours_logged_while_its_timer_runs_count_once(app: App) -> None:
    item = essay(app)
    app.do("start", id=item)
    app.at(f"{MON}10:00").do("log", id=item, start=f"{MON}08:00", end=f"{MON}10:00")
    assert done_min(app, item) == 60  # eight to nine; the timer has the rest
    app.at(f"{MON}10:30").do("stop")
    assert done_min(app, item) == 150


def test_what_the_review_says_happened_counts_once_too(app: App) -> None:
    item = essay(app)
    app.at(f"{MON}21:00").do("log", id=item, start=f"{MON}09:00", end=f"{MON}10:00")
    entry = {"item_id": item, "start": f"{MON}09:00", "end": f"{MON}11:00"}
    app.do("review_submit", entries=[entry])
    mine = [r for r in app.table("progress") if r["item_id"] == item and r["end_utc"][11:16] <= "15:00"]
    assert sum(r["minutes"] for r in mine) == 120
    app.do("review_submit", entries=[entry])  # sent again: nothing new, and no refusal of the whole evening
    mine = [r for r in app.table("progress") if r["item_id"] == item and r["end_utc"][11:16] <= "15:00"]
    assert sum(r["minutes"] for r in mine) == 120


def test_a_start_moved_back_over_logged_hours_is_refused_as_over_timed_ones(app: App) -> None:
    item = essay(app)
    app.at(f"{MON}10:00").do("log", id=item, start=f"{MON}09:00", end=f"{MON}10:00")
    app.do("start", id=item)
    app.at(f"{MON}10:20")
    with pytest.raises(FieldError, match="ended, at 10am"):
        app.do("started_at", at=f"{MON}09:30")


def test_a_sitting_drawn_over_logged_hours_is_one_with_them(app: App) -> None:
    item = essay(app)
    app.do("start", id=item)
    app.at(f"{MON}09:30").do("stop")
    app.at(f"{MON}11:00").do("log", id=item, start=f"{MON}10:00", end=f"{MON}11:00")
    app.do("sitting_edit", id=item, start=f"{MON}09:00", end=f"{MON}09:30",
           new_start=f"{MON}09:00", new_end=f"{MON}10:30")  # fmt: skip
    assert done_min(app, item) == 120


def monday_at_ten(folder: Path, way: str, monkeypatch: pytest.MonkeyPatch) -> tuple[bool, float | None]:
    """What the hours map learns from of a Monday 10am, once an hour planned there was timed, logged or never said:
    whether you worked, and how long it took beside the plan."""
    folder.mkdir()
    read: list[Seen] = []
    monkeypatch.setattr("friday.commands.learned.prices", lambda seen: read.extend(seen) or [])
    app = new_app(folder, now="2026-10-19T08:00", horizon_days=3)
    item = placed(app, "deep work @deep ~1h", ("10:00", "11:00"))
    replan(app.conn, app.now_utc)
    if way == "timed":
        app.at(f"{MON}10:00").do("start", id=item)
        app.at(f"{MON}11:00").do("stop")
    app.at(f"{MON}18:00")
    if way == "logged":
        app.do("log", id=item, start=f"{MON}10:00", end=f"{MON}11:00")
    app.at(f"{TUE}05:00")
    fit_energy(app.conn, load_settings(app.conn), app.now_utc, 1)
    return next((x.happened, x.speed) for x in read if (x.weekday, x.cell) == (0, 20))


def test_an_hour_you_logged_is_learned_as_one_you_worked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The Review no longer asks about it, so its answer no longer says so: the map would learn that hour slips."""
    timed, logged, unsaid = (monday_at_ten(tmp_path / way, way, monkeypatch) for way in ("timed", "logged", "unsaid"))
    assert (timed, logged, unsaid) == ((True, 1.0), (True, 1.0), (False, None))


# The progress bar moved while it's timed


def two_hours(app: App) -> int:
    return app.do("add", title="essay", duration_min=120, due="2026-10-21T17:00")["item"]["id"]


def test_the_bar_moved_while_timing_says_the_total_as_of_then(app: App) -> None:
    item = two_hours(app)
    app.do("start", id=item)
    app.at(f"{MON}09:58").do("progress", id=item, share=0.5)
    app.at(f"{MON}10:00").do("stop")
    assert (done_min(app, item), left(app, item)) == (62, 58)
    assert ahead(app, item) == 60


def test_start_over_while_timing_counts_only_whats_after_it(app: App) -> None:
    item = two_hours(app)
    app.do("start", id=item)
    app.at(f"{MON}09:40").do("progress", id=item, share=0)
    app.at(f"{MON}10:00").do("stop")
    assert (done_min(app, item), left(app, item)) == (20, 100)


def test_the_plan_agrees_before_the_timer_is_stopped(app: App) -> None:
    item = two_hours(app)
    app.do("start", id=item)
    app.at(f"{MON}10:00").do("progress", id=item, share=0.25)
    app.at(f"{MON}10:15")
    assert left(app, item) == 90 and ahead(app, item) == 75  # 30 min done, and 15 timed since


def test_it_is_one_sitting_on_the_calendar_and_as_long_as_you_sat(app: App) -> None:
    item = two_hours(app)
    app.do("start", id=item)
    for at in ("09:20", "09:21", "09:40"):  # dragged, and dragged again
        app.at(f"{MON}{at}").do("progress", id=item, share=0.25)
    app.at(f"{MON}10:00").do("stop")
    [drawn] = app.do("plan", start=f"{MON}04:00", end=f"{TUE}04:00")["sessions"]
    assert (drawn["start"], drawn["end"]) == (f"{MON}09:00", f"{MON}10:00")
    assert done_min(app, item) == 50


def test_a_sitting_under_five_minutes_is_still_nothing_with_the_bar_moved_in_it(app: App) -> None:
    item = two_hours(app)
    app.do("start", id=item)
    app.at(f"{MON}09:02").do("progress", id=item, share=0.5)
    out = app.at(f"{MON}09:04").do("stop")
    assert "too short to count" in out["message"]
    assert sources(app) == ["slider"] and done_min(app, item) == 60


def test_a_sitting_that_began_before_the_bar_moved_counts_its_last_minutes(app: App) -> None:
    item = two_hours(app)
    app.do("start", id=item)
    app.at(f"{MON}09:03").do("progress", id=item, share=0.5)
    app.at(f"{MON}09:06").do("stop")  # six minutes in all
    assert done_min(app, item) == 63


def test_the_one_started_last_is_still_the_timer(app: App) -> None:
    laundry, reading = two_hours(app), two_hours(app)
    app.do("start", id=laundry)
    app.at(f"{MON}09:30").do("start", id=reading, alongside=True)
    app.at(f"{MON}09:32").do("progress", id=laundry, share=0.5)
    timing = app.do("status")
    assert timing["timer"]["item_id"] == reading
    assert app.at(f"{MON}10:00").do("stop")["item_id"] == reading
    assert done_min(app, reading) == 30
    app.do("stop")
    assert done_min(app, laundry) == 88


def test_undo_puts_the_bar_and_the_timer_back(app: App) -> None:
    item = two_hours(app)
    app.do("start", id=item)
    was = [(t["item_id"], t["start_utc"]) for t in app.table("timer")]
    app.at(f"{MON}09:58").do("progress", id=item, share=0.5)
    app.do("undo", command_id=app.results[-1].command_id)
    assert [(t["item_id"], t["start_utc"]) for t in app.table("timer")] == was and app.table("progress") == []


def test_the_bar_moved_on_what_isnt_timed_leaves_the_timer_alone(app: App) -> None:
    item, other = two_hours(app), two_hours(app)
    app.do("start", id=other)
    app.at(f"{MON}09:58").do("progress", id=item, share=0.5)
    assert [t["start_utc"] for t in app.table("timer")] == ["2026-10-19T13:00Z"]
    assert sources(app) == ["slider"]


# A Start from the phone, late, for what was timed and stopped on the Mac since


def test_a_late_start_never_counts_what_the_mac_timed_since(app: App) -> None:
    item = two_hours(app)
    app.at(f"{MON}10:05").do("start", id=item)
    app.at(f"{MON}10:45").do("stop")
    app.at(f"{MON}11:00").do("start", id=item, at=f"{MON}10:00:05")
    app.do("stop")
    assert done_min(app, item) == 60  # ten to eleven; it was a hundred


def test_a_late_start_with_its_own_stop_behind_it_is_the_sitting_it_was(app: App) -> None:
    item = two_hours(app)
    app.at(f"{MON}13:00").do("start", id=item)
    app.at(f"{MON}14:00").do("stop")
    app.at(f"{MON}15:00").do("start", id=item, at=f"{MON}10:00:05")
    app.do("stop", id=item, at=f"{MON}10:30:05")
    assert done_min(app, item) == 90 and app.table("timer") == []


# Inside


def test_the_parts_of_a_span_nothing_covers() -> None:
    from friday.planner.timed import uncovered  # noqa: PLC0415

    assert uncovered(0, 60, []) == [(0, 60)]
    assert uncovered(0, 60, [(10, 20), (15, 30), (50, 90)]) == [(0, 10), (30, 50)]
    assert uncovered(0, 60, [(-5, 60)]) == [] == uncovered(0, 60, [(0, 30), (30, 60)])
    assert uncovered(10, 20, [(0, 5), (20, 30)]) == [(10, 20)]
