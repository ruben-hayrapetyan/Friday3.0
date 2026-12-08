"""When you really started what's being timed (8 Dec, the user: "can you also add changing the start time during the
work session (simimlar how you can say "forgot to stop""): earlier, when you began before pressing Start; later, when
you pressed it before you began. It times on from then; the sitting it records when it stops counts from then. Never
later than now, nor more than a day back, nor over its own last timed sitting (that time would count twice); Undo puts
the start back. A scratch Friday on Monday 19 October 2026, 9am."""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def essay(app: App) -> int:
    return app.do("add", text="essay due fri 5pm ~3h")["item"]["id"]


def timer_rows(app: App) -> list[tuple[str, str, int]]:
    return [(r["start_utc"], r["end_utc"], r["minutes"]) for r in app.table("progress") if r["source"] == "timer"]


def test_started_before_pressing_start_counts_from_then(app: App) -> None:
    item = essay(app)
    app.do("start", id=item)
    app.at("2026-10-19T09:40")
    out = app.do("started_at", at="2026-10-19T08:45")
    assert out["started"] == "2026-10-19T08:45" and out["minutes"] == 55 and out["message"] == (
        "Timing essay since 8:45am")  # fmt: skip
    assert app.do("status")["timer"]["started"] == "2026-10-19T08:45"
    assert app.do("now")["current"]["start"] == "2026-10-19T08:45"  # the bar's "Timing since"
    app.do("stop")
    assert timer_rows(app) == [("2026-10-19T12:45Z", "2026-10-19T13:40Z", 55)]
    assert app.do("item", id=item)["item"]["done_min"] == 55


def test_pressed_start_before_beginning_counts_from_when_you_began(app: App) -> None:
    item = essay(app)
    app.do("start", id=item)
    app.at("2026-10-19T09:40")
    app.do("started_at", at="2026-10-19T09:15")
    app.do("stop")
    assert timer_rows(app) == [("2026-10-19T13:15Z", "2026-10-19T13:40Z", 25)]


def test_later_than_now_or_more_than_a_day_back_is_refused(app: App) -> None:
    app.do("start", id=essay(app))
    app.at("2026-10-19T09:40")
    with pytest.raises(FieldError, match="later than now"):
        app.do("started_at", at="2026-10-19T09:45")
    with pytest.raises(FieldError, match="within the last day"):
        app.do("started_at", at="2026-10-18T09:30")
    assert app.do("status")["timer"]["started"] == "2026-10-19T09:00"  # as it was
    assert app.do("started_at", at="2026-10-19T09:40")["minutes"] == 0  # now itself: fine


def test_over_its_own_last_timed_sitting_is_refused_that_time_would_count_twice(app: App) -> None:
    item = essay(app)
    app.do("start", id=item)
    app.at("2026-10-19T09:30")
    app.do("stop")  # 9:00 to 9:30
    app.at("2026-10-19T10:00")
    app.do("start", id=item)
    app.at("2026-10-19T10:20")
    with pytest.raises(FieldError, match="after its last timed sitting ended, at 9:30am"):
        app.do("started_at", at="2026-10-19T09:20")
    app.do("started_at", at="2026-10-19T09:30")  # right after it: fine
    app.do("stop")
    assert [m for _, _, m in timer_rows(app)] == [30, 50] and app.do("item", id=item)["item"]["done_min"] == 80


def test_another_things_sittings_dont_stand_in_its_way(app: App) -> None:
    """Two things at once is yours to say (alongside): another's sitting before it is no reason to refuse."""
    other = app.do("add", text="laundry ~1h")["item"]["id"]
    app.do("start", id=other)
    app.at("2026-10-19T09:30")
    item = essay(app)
    app.do("start", id=item)  # laundry stops at 9:30
    app.at("2026-10-19T09:50")
    assert app.do("started_at", at="2026-10-19T09:10")["started"] == "2026-10-19T09:10"


def test_with_two_timed_it_changes_the_one_named_else_the_last_started(app: App) -> None:
    laundry = app.do("add", text="laundry ~1h")["item"]["id"]
    item = essay(app)
    app.do("start", id=laundry)
    app.at("2026-10-19T09:10")
    app.do("start", id=item, alongside=True)
    app.at("2026-10-19T09:30")
    app.do("started_at", at="2026-10-19T09:05")  # the essay, started last
    app.do("started_at", id=laundry, at="2026-10-19T08:50")
    started = {t["item_id"]: t["start_utc"] for t in app.table("timer")}
    assert started == {laundry: "2026-10-19T12:50Z", item: "2026-10-19T13:05Z"}


def test_with_nothing_timed_it_says_so(app: App) -> None:
    with pytest.raises(FieldError, match="nothing is being timed"):
        app.do("started_at", at="2026-10-19T08:30")
    item = essay(app)
    with pytest.raises(FieldError, match=f"T{item} isn't being timed"):
        app.do("started_at", id=item, at="2026-10-19T08:30")


def test_undo_puts_the_start_back(app: App) -> None:
    app.do("start", id=essay(app))
    app.at("2026-10-19T09:40")
    changed = app.full("started_at", payload={"at": "2026-10-19T08:30"}, provisional=False)
    assert app.do("status")["timer"]["started"] == "2026-10-19T08:30"
    app.do("undo", command_id=changed.command_id)
    assert app.do("status")["timer"]["started"] == "2026-10-19T09:00"
