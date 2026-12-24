"""An event's three choices (12 Nov: "the work through it button should not be the same as the skip button"): going,
working through it (there, but its time is work's, drawn as it is) and skipping it (not going, crossed out)."""

from pathlib import Path

import pytest

from friday.api.types import BlockOut, ItemOut
from friday.commands.queries import optional_marked
from friday.commands.registry import Ctx
from friday.commands.writer import Writer
from friday.core.items import FieldError
from friday.core.time import parse_utc
from friday.planner.service import replan
from friday.planner.snapshot import EVENTS_GOING
from friday.planner.store import kv_get, load_settings
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def lecture(app: App) -> int:
    return app.do("add", title="Lecture", when="fixed", start="2026-10-20T10:00", end="2026-10-20T11:00")["item"]["id"]


def facts(app: App, item_id: int) -> dict:
    return app.do("item", id=item_id)["item"]


def test_working_through_frees_its_time_but_isnt_skipping(app: App) -> None:
    event = lecture(app)
    app.do("event_choice", id=event, choice="through")
    assert facts(app, event)["left_out"] == "through"
    assert app.conn.execute("SELECT blocks_time FROM items WHERE id = ?", [event]).fetchone()[0] == 0
    app.do("event_choice", id=event, choice="skip")
    assert facts(app, event)["left_out"] == "skipped"
    app.do("event_choice", id=event, choice="going")
    assert facts(app, event)["left_out"] is None
    assert app.conn.execute("SELECT blocks_time FROM items WHERE id = ?", [event]).fetchone()[0] == 1


def test_going_or_skipping_lets_go_of_the_to_do_its_time_was_for(app: App) -> None:
    event = lecture(app)
    essay = app.do("add", title="Essay", duration_min=60)["item"]["id"]
    app.do("event_choice", id=event, choice="through")
    app.do("event_hold", id=event, task_id=essay)
    assert facts(app, event)["holds"]["id"] == essay
    app.do("event_choice", id=event, choice="skip")
    assert facts(app, event)["holds"] is None


def test_a_choice_is_undone_whole(app: App) -> None:
    event = lecture(app)
    made = app.full("event_choice", payload={"id": event, "choice": "through"})
    app.do("undo", command_id=made.command_id)
    assert facts(app, event)["left_out"] is None


def test_only_an_event_has_these_choices(app: App) -> None:
    essay = app.do("add", title="Essay", duration_min=60)["item"]["id"]
    with pytest.raises(FieldError, match="isn't an event"):
        app.do("event_choice", id=essay, choice="skip")


# Marked free in its calendar (16 Nov, a client's note: free events had none of the three choices; worked through by
# default; one that takes your time comes first in the Now bar, even begun later)


def free_event(app: App, start: str = "2026-10-20T10:00", end: str = "2026-10-20T11:00") -> int:
    return app.do("add", title="Office hours", when="fixed", start=start, end=end, free=True)["item"]["id"]


def test_a_free_event_is_worked_through_until_you_choose(app: App) -> None:
    event = free_event(app)
    assert facts(app, event)["left_out"] == "free"  # the card reads it as Work through it


def test_going_to_a_free_event_makes_it_take_your_time_in_friday_only(app: App) -> None:
    event = free_event(app)
    app.do("event_choice", id=event, choice="going")
    assert facts(app, event)["left_out"] is None
    assert kv_get(app.conn, EVENTS_GOING, []) == [event]
    assert app.conn.execute("SELECT free FROM items WHERE id = ?", [event]).fetchone()[0] == 1  # still free there
    app.do("event_choice", id=event, choice="through")
    assert facts(app, event)["left_out"] == "through" and kv_get(app.conn, EVENTS_GOING, []) == []
    app.do("event_choice", id=event, choice="skip")
    assert facts(app, event)["left_out"] == "skipped"
    app.do("event_choice", id=event, choice="going")
    assert facts(app, event)["left_out"] is None


def test_going_to_a_busy_event_isnt_kept_as_going_to_a_free_one(app: App) -> None:
    app.do("event_choice", id=lecture(app), choice="going")
    assert kv_get(app.conn, EVENTS_GOING, []) in ([], None)


def test_the_plan_keeps_work_off_a_free_event_only_once_youre_going(app: App) -> None:
    app.at("2026-10-20T08:00")
    event = free_event(app, "2026-10-20T09:00", "2026-10-20T17:00")
    app.do("add", title="Essay", duration_min=120, due="2026-10-20T18:00")

    def work_inside() -> int:
        replan(app.conn, app.now_utc)
        plan_id = max(b["plan_id"] for b in app.table("blocks"))
        lo, hi = parse_utc("2026-10-20T13:00Z"), parse_utc("2026-10-20T21:00Z")  # 9am to 5pm, New York
        return sum(1 for b in app.table("blocks") if b["plan_id"] == plan_id and b["item_id"] != event
                   and parse_utc(b["start_utc"]) < hi and parse_utc(b["end_utc"]) > lo)  # fmt: skip

    assert work_inside() > 0  # worked through: its day is work's
    app.do("event_choice", id=event, choice="going")
    assert work_inside() == 0


def test_the_now_bar_shows_the_event_that_takes_your_time_even_begun_later(app: App) -> None:
    free = free_event(app, "2026-10-20T10:00", "2026-10-20T12:00")
    busy = app.do("add", title="Lab", when="fixed", start="2026-10-20T10:30", end="2026-10-20T11:30")["item"]["id"]
    app.at("2026-10-20T10:45")
    assert app.do("now")["current"]["item_id"] == busy
    app.do("event_choice", id=free, choice="going")
    assert app.do("now")["current"]["item_id"] == free  # going, it takes your time, and it began first


def test_a_free_event_shows_when_nothing_else_is_on_and_doesnt_end_your_free_time(app: App) -> None:
    free = free_event(app, "2026-10-20T10:00", "2026-10-20T11:00")
    later = free_event(app, "2026-10-20T13:00", "2026-10-20T14:00")
    busy = app.do("add", title="Lab", when="fixed", start="2026-10-20T15:00", end="2026-10-20T16:00")["item"]["id"]
    app.at("2026-10-20T10:15")
    now = app.do("now")
    assert now["current"]["item_id"] == free
    assert now["next"]["item_id"] == busy and later != busy  # the free one at 1pm isn't what ends your free time


# An optional event (gym). 23 Dec, the audit: its card sent two changes for one press, "I'm going" and "keep it", so ⌘Z
# took back only the last: still kept, on its old choice.


def gym(app: App) -> int:
    app.do("event_optional", title="Gym", mode="optional")
    return app.do("add", title="Gym", when="fixed", start="2026-10-20T18:00", end="2026-10-20T19:00")["item"]["id"]


def kept(app: App) -> list[int]:
    return kv_get(app.conn, "events_kept", []) or []


def in_plan(app: App, item_id: int) -> tuple:
    event = next(f for f in app.do("plan")["fixed"] if f["id"] == item_id)
    return event["optional"], event["going"], event["left_out"]


def test_going_to_an_optional_event_keeps_it_in_the_same_change(app: App) -> None:
    event = gym(app)
    assert in_plan(app, event) == (True, False, None)
    made = app.full("event_choice", payload={"id": event, "choice": "going"})
    assert in_plan(app, event) == (True, True, None) and kept(app) == [event]
    app.do("undo", command_id=made.command_id)
    assert in_plan(app, event) == (True, False, None) and kept(app) == []


@pytest.mark.parametrize(("choice", "left_out"), [("through", "through"), ("skip", "skipped")])
def test_not_going_after_all_lets_go_of_it_and_one_undo_has_it_back(app: App, choice: str, left_out: str) -> None:
    event = gym(app)
    app.do("event_choice", id=event, choice="going")
    made = app.full("event_choice", payload={"id": event, "choice": choice})
    assert kept(app) == [] and facts(app, event)["left_out"] == left_out
    app.do("undo", command_id=made.command_id)
    assert in_plan(app, event) == (True, True, None)


def test_an_app_that_still_sends_both_ends_the_same(app: App) -> None:
    event = gym(app)
    app.do("event_keep", id=event, going=True)
    app.do("event_choice", id=event, choice="going")
    assert kept(app) == [event]
    app.do("event_choice", id=event, choice="skip")
    app.do("event_keep", id=event, going=False)
    assert kept(app) == []


# 24 Dec, the audit: a skipped optional event was still said to give way to the work in its time, so the phone went on
# asking "Skip?" of it after you'd answered, and the Mac did again once its plan was read.


def in_its_time(app: App, event: int, choice: str | None) -> tuple:
    """The plan's event as marked with an essay planned in its time, after a choice."""
    if choice:
        app.do("event_choice", id=event, choice=choice)
    essay = BlockOut(
        key="T9@2026-10-20T18:00", item_id=9, title="Essay", start="2026-10-20T18:00", end="2026-10-20T19:00"
    )
    ctx = Ctx(app.conn, Writer(app.conn, 1), app.now_utc, "you", 1, load_settings(app.conn, 1))
    (marked,) = optional_marked(ctx, [ItemOut.model_validate(facts(app, event))], [essay])
    return marked.optional, marked.left_out, marked.gives_way_to


def test_an_optional_event_youve_answered_for_no_longer_gives_way(app: App) -> None:
    event = gym(app)
    assert in_its_time(app, event, None) == (True, None, "Essay")
    assert in_its_time(app, event, "skip") == (True, "skipped", None)
    assert in_its_time(app, event, "through") == (True, "through", None)
    assert in_its_time(app, event, "going") == (True, None, None)


# 24 Dec, the audit: an all-day event (a birthday) was offered the three choices though it takes no time: skipping it
# changed nothing, and going to it after that took the whole day from work.


def whole_day(app: App, **more: object) -> int:
    given = {"when": "fixed", "start": "2026-10-20T00:00", "end": "2026-10-21T00:00"}
    return app.do("add", **({"title": "Sam's birthday"} | given | more))["item"]["id"]


def test_going_to_an_all_day_event_doesnt_take_the_day_from_work(app: App) -> None:
    birthday = whole_day(app)
    assert facts(app, birthday)["blocks_time"] is False
    for choice in ("going", "skip", "going", "through", "going"):
        said = app.do("event_choice", id=birthday, choice=choice)["message"]
        assert (facts(app, birthday)["blocks_time"], facts(app, birthday)["left_out"]) == (False, None), choice
        assert "work keeps off" not in said, said
    app.conn.execute("UPDATE items SET free = 1 WHERE id = ?", [birthday])  # marked free in its calendar: the same
    app.do("event_choice", id=birthday, choice="going")
    assert facts(app, birthday)["blocks_time"] is False and (kv_get(app.conn, EVENTS_GOING, []) or []) == []


def test_one_that_does_keep_its_day_from_work_can_be_let_go_and_says_so(app: App) -> None:
    away = whole_day(app, title="Away", blocks_time=True)
    assert facts(app, away)["blocks_time"] is True
    made = app.full("event_choice", payload={"id": away, "choice": "skip"})
    assert facts(app, away)["blocks_time"] is False
    app.do("undo", command_id=made.command_id)
    assert facts(app, away)["blocks_time"] is True
    timed = lecture(app)
    assert facts(app, timed)["blocks_time"] is True
    essay = app.do("add", title="Essay", duration_min=60)["item"]["id"]
    assert facts(app, essay)["blocks_time"] is None  # not an event


# 24 Dec, the user's answer: skipped, an all-day event that kept its day from work said nothing of it: its card had no
# way back but Undo, and it wasn't crossed out. Friday remembers which ones you skip, and that they kept their day.


def test_an_all_day_event_you_skip_says_so_and_has_a_way_back(app: App) -> None:
    fair = whole_day(app, title="Career fair", blocks_time=True)
    other = whole_day(app, title="Away", blocks_time=True, start="2026-10-21T00:00", end="2026-10-22T00:00")
    app.do("event_choice", id=fair, choice="skip")
    assert (facts(app, fair)["blocks_time"], facts(app, fair)["left_out"]) == (False, "skipped")
    assert in_plan(app, fair)[2] == "skipped", "the calendar crosses it out"
    assert facts(app, other)["left_out"] is None
    app.do("event_choice", id=fair, choice="skip")  # said twice (an old page): still the way back
    made = app.full("event_choice", payload={"id": fair, "choice": "going"})
    assert (facts(app, fair)["blocks_time"], facts(app, fair)["left_out"]) == (True, None), "its day kept again"
    app.do("undo", command_id=made.command_id)
    assert (facts(app, fair)["blocks_time"], facts(app, fair)["left_out"]) == (False, "skipped")


def test_an_all_day_event_you_skip_is_undone_whole(app: App) -> None:
    fair = whole_day(app, title="Career fair", blocks_time=True)
    made = app.full("event_choice", payload={"id": fair, "choice": "skip"})
    app.do("undo", command_id=made.command_id)
    assert (facts(app, fair)["blocks_time"], facts(app, fair)["left_out"]) == (True, None)
    app.do("event_choice", id=fair, choice="skip")
    app.do("event_choice", id=fair, choice="through")  # worked through instead (the phone's card offers it)
    assert (facts(app, fair)["blocks_time"], facts(app, fair)["left_out"]) == (False, None)


def test_one_skipped_then_made_to_keep_its_day_or_given_a_time_isnt_skipped(app: App) -> None:
    fair = whole_day(app, title="Career fair", blocks_time=True)
    app.do("event_choice", id=fair, choice="skip")
    app.do("edit", id=fair, blocks_time=True)
    assert facts(app, fair)["left_out"] is None
    app.do("event_choice", id=fair, choice="skip")
    app.do("edit", id=fair, start="2026-10-20T10:00", end="2026-10-20T12:00", blocks_time=True)
    assert facts(app, fair)["left_out"] is None


def test_marked_free_in_its_calendar_skipped_is_still_skipped(app: App) -> None:
    fair = whole_day(app, title="Career fair", blocks_time=True, free=True)
    app.do("event_choice", id=fair, choice="skip")
    assert facts(app, fair)["left_out"] == "skipped"
