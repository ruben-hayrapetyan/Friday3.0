"""Your hours counted once when a sitting or an answer is put right (23 Dec, the audit). A corrected sitting was
written anew, after the progress slider, so the time came on top of the number you'd set; drawn over another sitting,
the time they share counted twice; and an answer about the afternoon took back the morning's. Monday 19 October 2026."""

from pathlib import Path

import pytest

from friday.planner.service import replan
from tests.commands.helpers import App, new_app
from tests.commands.test_review_gaps import busy, done_min, gap, gaps, placed


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=3)


def essay(app: App) -> int:
    return app.do("add", title="Essay", duration_min=240)["item"]["id"]


def sat(app: App, item: int, start: str, end: str) -> None:
    app.at(f"2026-10-19T{start}").do("start", id=item)
    app.at(f"2026-10-19T{end}").do("stop")


def correct(app: App, item: int, was: tuple[str, str], now: tuple[str, str]) -> None:
    spans = dict(zip(("start", "end", "new_start", "new_end"), (*was, *now), strict=True))
    app.do("sitting_edit", id=item, **{k: f"2026-10-19T{v}" for k, v in spans.items()})


def drawn(app: App) -> list[tuple[str, str]]:
    day = app.do("plan", start="2026-10-19T00:00", end="2026-10-20T00:00")
    return [(s["start"][11:], s["end"][11:]) for s in day["sessions"]]


# The slider


@pytest.mark.parametrize(("share", "total"), [(0.5, 120), (0.0, 0)], ids=["half done", "start over"])
def test_a_sitting_corrected_after_the_slider_leaves_the_number_you_set(app: App, share: float, total: int) -> None:
    item = essay(app)
    sat(app, item, "09:00", "10:00")
    app.do("progress", id=item, share=share)
    correct(app, item, ("09:00", "10:00"), ("09:00", "09:45"))
    assert done_min(app, item) == total and drawn(app) == [("09:00", "09:45")]


def test_one_from_after_the_slider_changes_what_was_added_since(app: App) -> None:
    item = essay(app)
    app.do("progress", id=item, share=0.25)
    sat(app, item, "10:00", "11:00")
    correct(app, item, ("10:00", "11:00"), ("10:00", "10:30"))
    assert done_min(app, item) == 60 + 30


def test_a_sitting_the_slider_was_moved_in_the_middle_of_keeps_the_part_since(app: App) -> None:
    item = essay(app)
    sat(app, item, "09:00", "09:30")
    app.do("progress", id=item, share=0.5)
    sat(app, item, "09:30", "10:00")
    assert done_min(app, item) == 150
    correct(app, item, ("09:00", "10:00"), ("09:00", "09:45"))
    assert done_min(app, item) == 120 + 15 and drawn(app) == [("09:00", "09:45")]


def test_undo_of_a_correction_puts_the_sitting_back(app: App) -> None:
    item = essay(app)
    sat(app, item, "09:00", "10:00")
    before = app.table("progress")
    correct(app, item, ("09:00", "10:00"), ("09:10", "09:45"))
    app.do("undo", command_id=app.results[-1].command_id)
    assert app.table("progress") == before


# Over another sitting


def test_a_sitting_drawn_over_another_of_the_same_task_is_one_with_it(app: App) -> None:
    item = essay(app)
    sat(app, item, "09:00", "10:00")
    sat(app, item, "11:00", "12:00")
    correct(app, item, ("11:00", "12:00"), ("09:00", "12:00"))  # "I never really stopped"
    assert done_min(app, item) == 180 and drawn(app) == [("09:00", "12:00")]


def test_drawn_partly_over_it_none_of_either_is_lost(app: App) -> None:
    item = essay(app)
    sat(app, item, "09:00", "10:00")
    sat(app, item, "11:00", "12:00")
    correct(app, item, ("11:00", "12:00"), ("09:30", "11:30"))
    assert done_min(app, item) == 150 and drawn(app) == [("09:00", "11:30")]


def test_another_tasks_sitting_and_one_that_only_touches_are_left_alone(app: App) -> None:
    item, other = essay(app), app.do("add", title="Laundry", duration_min=60)["item"]["id"]
    sat(app, other, "09:00", "10:00")
    sat(app, item, "11:00", "12:00")
    correct(app, item, ("11:00", "12:00"), ("09:30", "12:00"))
    assert (done_min(app, item), done_min(app, other)) == (150, 60)


# An answer is about what was asked


def two_blocks(app: App) -> int:
    item = placed(app, "essay due wed ~2h", ("09:00", "10:00"), ("14:00", "15:00"))
    busy(app, "10:00", "14:00")
    replan(app.conn, app.now_utc)
    return item


@pytest.mark.parametrize(
    ("said", "total"),
    [({"status": "not_done"}, 60), ({"status": "partial", "minutes": 30}, 90), ({"status": "done"}, 120)],
)
def test_the_evenings_answer_leaves_the_mornings_as_you_gave_it(app: App, said: dict, total: int) -> None:
    item = two_blocks(app)
    app.at("2026-10-19T12:00").do("review_task", item_id=item, status="done")
    app.at("2026-10-19T18:00")
    assert gap(app, item)["planned_min"] == 60  # the afternoon's hour is what it asks about
    app.do("review_task", item_id=item, **said)
    assert done_min(app, item) == total


def test_a_morning_you_said_you_missed_stays_missed(app: App) -> None:
    item = two_blocks(app)
    app.at("2026-10-19T12:00").do("settle", block_key=f"T{item}@2026-10-19T09:00", status="not_done")
    app.at("2026-10-19T18:00").do("review_task", item_id=item, status="done")
    assert done_min(app, item) == 60


def test_with_all_of_it_answered_a_new_answer_is_for_all_of_it(app: App) -> None:
    item = two_blocks(app)
    app.at("2026-10-19T12:00").do("review_task", item_id=item, status="done")
    app.at("2026-10-19T18:00").do("review_task", item_id=item, status="done")
    app.do("review_task", item_id=item, status="partial", minutes=30)
    assert done_min(app, item) == 30 and gap(app, item)["done_min"] == 30


# The night's close, and the slider


@pytest.mark.parametrize(
    ("said", "total"),
    [({"status": "done"}, 120), ({"status": "partial", "minutes": 30}, 30), ({"status": "not_done"}, 0)],
)
def test_yesterday_answered_after_the_night_closed_it_counts_as_you_say(app: App, said: dict, total: int) -> None:
    """Found on the way: the hour assumed at night and the one you answered both counted, and "None" took neither."""
    item = two_blocks(app)
    app.at("2026-10-20T04:00").do("close_day")
    assert done_min(app, item) == 120
    app.at("2026-10-20T09:00").do("review_task", date="2026-10-19", item_id=item, **said)
    assert done_min(app, item) == total


def test_a_block_missed_yesterday_said_so_on_the_calendar_isnt_done(app: App) -> None:
    item = two_blocks(app)
    app.at("2026-10-20T04:00").do("close_day")
    app.at("2026-10-20T09:00").do("settle", block_key=f"T{item}@2026-10-19T14:00", status="not_done")
    assert done_min(app, item) == 60


def test_a_days_review_leaves_what_the_plan_no_longer_holds(app: App) -> None:
    """A day days back, its blocks gone from the plan: what the night counted then isn't taken away by its Review."""
    item = two_blocks(app)
    app.at("2026-10-20T04:00").do("close_day")
    app.conn.execute("DELETE FROM blocks WHERE start_utc < '2026-10-20'")
    app.at("2026-10-24T09:00").do("review_submit", date="2026-10-19", entries=[])
    assert done_min(app, item) == 120


def test_time_before_the_slider_isnt_asked_about(app: App) -> None:
    """ "A quarter done", said in the evening, says the day's work too; asked all the same, "All of it" came on top."""
    item = two_blocks(app)
    app.at("2026-10-19T12:00").do("progress", id=item, share=0.25)
    assert gaps(app) == []
    app.at("2026-10-19T18:00")
    assert gap(app, item)["planned_min"] == 60  # only the afternoon's, which came after
    app.do("review_task", item_id=item, status="done")
    assert done_min(app, item) == 30 + 60


def test_an_answer_changed_after_the_slider_leaves_the_number_you_set(app: App) -> None:
    item = two_blocks(app)
    app.at("2026-10-19T12:00").do("review_task", item_id=item, status="done")
    app.do("progress", id=item, share=0.5)
    app.do("review_task", item_id=item, status="partial", minutes=45)
    assert done_min(app, item) == 60
