"""A pin holds (27 Oct: "my pinned timeslots keep moving"). A block pinned on the night before climbing club, with "no
work after 10pm the night before climbing club" (Always), was moved to another evening by the next replan, again each
time it was put back: a rule's forbid outranked the pin. Now no rule forbids a pin, and keeping one outweighs a
later evening; only work that would be late moves it."""

from pathlib import Path

import pytest

from friday.commands.registry import PHONE
from friday.core.items import FieldError
from friday.core.rule_text import read
from friday.planner.service import replan
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=3)


def blocks_of(app: App, item_id: int) -> list[tuple[str, str]]:
    return [(b["start"], b["end"]) for b in app.do("plan")["blocks"] if b["item_id"] == item_id]


def test_a_pin_on_the_night_before_holds_against_the_rule(app: App) -> None:
    app.do("add", title="Climbing Club", when="fixed", start="2026-10-21T06:00", end="2026-10-21T08:00")
    said = "no work after 10pm the night before climbing club"
    app.do("rule_add", text=said, strength="Always")
    assert read(said)[0] is not None
    essay = app.do("add", text="essay due wed ~3h")["item"]["id"]
    app.do("pin", id=essay, start="2026-10-20T21:00", end="2026-10-21T00:00", kind="preferred")
    for _ in range(2):  # and again: it stays
        replan(app.conn, app.now_utc)
        assert blocks_of(app, essay) == [("2026-10-20T21:00", "2026-10-21T00:00")]


def test_a_late_pin_holds_against_a_later_evening(app: App) -> None:
    essay = app.do("add", text="essay due wed ~2h")["item"]["id"]
    app.do("pin", id=essay, start="2026-10-19T22:30", end="2026-10-20T00:30", kind="preferred")
    replan(app.conn, app.now_utc)
    assert blocks_of(app, essay) == [("2026-10-19T22:30", "2026-10-20T00:30")]


def test_a_pin_still_gives_way_to_work_being_late(app: App) -> None:
    essay = app.do("add", text="essay due mon 18:00 ~2h")["item"]["id"]
    report = app.do("add", text="report due mon 13:00 ~3h")["item"]["id"]  # needs 10–13, where the essay is pinned
    app.do("pin", id=essay, start="2026-10-19T10:00", end="2026-10-19T12:00", kind="preferred")
    replan(app.conn, app.now_utc)
    assert all(e <= "2026-10-19T13:00" for _, e in blocks_of(app, report))


# 24 Dec, the audit: a block dragged on the phone to 3 to 4pm on Monday, with the Mac asleep until Tuesday, was answered
# "Pinned Essay 3 to 4pm", and went back to its old place on Wednesday without the pin it had there.


@pytest.mark.parametrize("actor", ["you", PHONE])
@pytest.mark.parametrize("kind", ["preferred", "locked"])
def test_a_pin_to_a_time_that_has_passed_is_refused_and_the_old_one_stays(app: App, actor: str, kind: str) -> None:
    essay = app.do("add", title="Essay", duration_min=60, due="2026-10-23T23:00")["item"]["id"]
    app.do("pin", id=essay, start="2026-10-21T15:00", end="2026-10-21T16:00", kind=kind)
    replan(app.conn, app.now_utc)
    pins = app.table("pins")
    app.at("2026-10-20T09:00").actor = actor
    moved = {"start": "2026-10-19T15:00", "end": "2026-10-19T16:00", "from_start": "2026-10-21T15:00",
             "from_end": "2026-10-21T16:00"}  # fmt: skip
    with pytest.raises(FieldError, match="That time has passed, so it stays where it was"):
        app.do("pin", id=essay, kind=kind, **moved)
    assert app.table("pins") == pins
    replan(app.conn, app.now_utc)
    assert blocks_of(app, essay) == [("2026-10-21T15:00", "2026-10-21T16:00")]


def test_a_pin_to_a_time_half_gone_holds_what_is_left_of_it(app: App) -> None:
    essay = app.do("add", title="Essay", duration_min=60, due="2026-10-23T23:00")["item"]["id"]
    app.at("2026-10-19T15:30").do("pin", id=essay, start="2026-10-19T15:00", end="2026-10-19T16:00", kind="locked")
    assert [p["kind"] for p in app.table("pins")] == ["locked"]
    with pytest.raises(FieldError, match="has passed"):  # with no end given, its own length says where it ends
        app.do("pin", id=essay, start="2026-10-19T14:00", kind="locked")
    with pytest.raises(FieldError, match="has passed"):  # over this very minute
        app.do("pin", id=essay, start="2026-10-19T14:30", end="2026-10-19T15:30", kind="locked")


def test_letting_go_of_a_pin_thats_gone_already_is_done(app: App) -> None:
    """24 Dec, the audit: let go on the phone after the Mac had let it go, it said "reload the page"; the phone has
    none, and what was asked for was so already."""
    essay = app.do("add", title="Essay", duration_min=60)["item"]["id"]
    app.do("pin", id=essay, start="2026-10-20T15:00", end="2026-10-20T16:00", kind="preferred")
    gone = app.table("pins")[0]["id"]
    app.do("unpin", id=essay)
    assert app.do("unpin", id=essay)["message"] == "Friday decides when already"
    with pytest.raises(FieldError) as said:  # one pin of several, by its number
        app.do("unpin", id=essay, pin_id=gone)
    assert str(said.value).endswith("That pin isn't there any more")
    with pytest.raises(FieldError, match="it may have been deleted"):
        app.do("unpin", id=999)
