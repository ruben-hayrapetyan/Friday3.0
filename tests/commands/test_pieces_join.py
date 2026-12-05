"""Back-to-back pieces of a to-do are one block only when nothing changes between them (4 Dec, a tester's notes:
finals prep worked through two events, Mann 370 and then Uris, was one block 9:00-16:00 "in Mann 370"; the user: "if
nothing chnages, then dont leave space but if something does (eg two differnet locks, etc) then leave space"). Two pins
of a to-do that meet (two events it's held in, two locks) are two blocks, the later starting after your breathing room.
Black box through the commands and a replan; glass box on pin_slots and pin_edges."""

from pathlib import Path

import pytest

from friday.core.settings import RuleSpec, breathing_room
from friday.core.time import format_local, parse_utc, to_local
from friday.planner.service import replan
from tests.commands.helpers import TZ, App, new_app

DAY = "2026-10-20"  # Tuesday; the app's now is Monday 9am


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def room(app: App, minutes: str) -> None:
    rules = app.do("settings")["rules"]
    for r in rules:
        if r["name"] == "buffer":
            r["params"] = {**r["params"], "minutes": minutes}
    app.do("settings_set", key="rules", value=rules)


def event(app: App, title: str, start: str, end: str, where: str | None = None) -> int:
    given = {"location": where} if where else {}
    return app.do("add", title=title, when="fixed", start=f"{DAY}T{start}", end=f"{DAY}T{end}", **given)["item"]["id"]


def task(app: App, minutes: int, title: str = "finals prep", shape: str | None = None) -> int:
    given = {"shape": shape} if shape else {}  # one sitting unless said, as a to-do this long is made
    return app.do("add", title=title, duration_min=minutes, due="2026-10-23T17:00", firmness="hard", **given)["item"][
        "id"
    ]


def hold(app: App, event_id: int, task_id: int) -> None:
    app.do("event_choice", id=event_id, choice="through")
    app.do("event_hold", id=event_id, task_id=task_id)


def blocks(app: App, item_id: int, day: str = DAY) -> list[tuple[str, str]]:
    """The to-do's blocks on the day, as stored, local hh:mm, not joined."""
    replan(app.conn, app.now_utc)
    plan = app.table("plans")[-1]["id"]
    hm = lambda u: format_local(to_local(parse_utc(u), TZ))  # noqa: E731
    return sorted(
        (hm(b["start_utc"])[11:], hm(b["end_utc"])[11:])
        for b in app.table("blocks")
        if b["plan_id"] == plan and b["item_id"] == item_id and hm(b["start_utc"]).startswith(day)
    )


# --- black box: two events the to-do is held in --------------------------------------------------------------------


def test_the_testers_case_two_rooms_back_to_back_are_two_blocks_with_breathing_room(app: App) -> None:
    room(app, "15m")
    prep = task(app, 240)
    hold(app, event(app, "Review", "10:00", "12:00", "Mann 370"), prep)
    hold(app, event(app, "Review", "12:00", "14:00", "Uris 4B04"), prep)
    assert blocks(app, prep) == [("10:00", "12:00"), ("12:15", "14:00")]  # was one block, 10:00-14:00


def test_a_to_do_you_split_yourself_the_same(app: App) -> None:
    room(app, "15m")
    prep = task(app, 240, shape="split")
    hold(app, event(app, "Review", "10:00", "12:00", "Mann 370"), prep)
    hold(app, event(app, "Review", "12:00", "14:00", "Uris 4B04"), prep)
    assert blocks(app, prep) == [("10:00", "12:00"), ("12:15", "14:00")]


def test_the_quarter_hour_the_room_took_is_planned_elsewhere_not_beside_them(app: App) -> None:
    room(app, "15m")
    prep = task(app, 240, shape="split")
    hold(app, event(app, "Review", "10:00", "12:00", "Mann 370"), prep)
    hold(app, event(app, "Review", "12:00", "14:00", "Uris 4B04"), prep)
    replan(app.conn, app.now_utc)
    plan = app.table("plans")[-1]["id"]
    planned = sum(
        (parse_utc(b["end_utc"]) - parse_utc(b["start_utc"]))
        for b in app.table("blocks")
        if b["plan_id"] == plan and b["item_id"] == prep
    )
    assert planned == 240  # the whole to-do, the 15 minutes somewhere else
    assert ("09:45", "10:00") not in blocks(app, prep) and ("14:00", "14:15") not in blocks(app, prep)


def test_with_no_breathing_room_set_they_are_two_blocks_touching(app: App) -> None:
    prep = task(app, 240)
    hold(app, event(app, "Review A", "10:00", "12:00"), prep)
    hold(app, event(app, "Review B", "12:00", "14:00"), prep)
    assert blocks(app, prep) == [("10:00", "12:00"), ("12:00", "14:00")]


def test_two_events_in_the_same_room_are_still_two_things(app: App) -> None:
    room(app, "15m")
    prep = task(app, 240)
    hold(app, event(app, "Office hours", "10:00", "12:00", "Uris 4B04"), prep)
    hold(app, event(app, "Study hall", "12:00", "14:00", "Uris 4B04"), prep)
    assert blocks(app, prep) == [("10:00", "12:00"), ("12:15", "14:00")]


def test_events_apart_by_more_than_the_room_keep_their_own_times(app: App) -> None:
    room(app, "15m")
    prep = task(app, 180)
    hold(app, event(app, "Review A", "10:00", "11:00"), prep)
    hold(app, event(app, "Review B", "11:30", "13:30"), prep)
    assert blocks(app, prep) == [("10:00", "11:00"), ("11:30", "13:30")]


def test_a_gap_shorter_than_the_room_is_made_up_to_it(app: App) -> None:
    room(app, "30m")
    prep = task(app, 240)
    hold(app, event(app, "Review A", "10:00", "12:00"), prep)
    hold(app, event(app, "Review B", "12:15", "14:15"), prep)
    assert blocks(app, prep) == [("10:00", "12:00"), ("12:30", "14:15")]


def test_one_event_is_one_block(app: App) -> None:
    room(app, "15m")
    prep = task(app, 240)
    hold(app, event(app, "Review", "10:00", "14:00", "Mann 370"), prep)
    assert blocks(app, prep) == [("10:00", "14:00")]


def test_three_events_in_a_row(app: App) -> None:
    room(app, "15m")
    prep = task(app, 360)
    for start, end, where in [("09:00", "11:00", "Mann"), ("11:00", "13:00", "Uris"), ("13:00", "15:00", "Olin")]:
        hold(app, event(app, f"Review {where}", start, end, where), prep)
    assert blocks(app, prep) == [("09:00", "11:00"), ("11:15", "13:00"), ("13:15", "15:00")]


def test_another_to_do_in_the_next_event_has_nothing_to_wait_for(app: App) -> None:
    # breathing room between two different to-dos is the buffer rule's, priced as before; no pin moves for it
    room(app, "15m")
    prep, essay = task(app, 120), task(app, 120, "essay")
    hold(app, event(app, "Review A", "10:00", "12:00"), prep)
    hold(app, event(app, "Review B", "12:00", "14:00"), essay)
    assert (blocks(app, prep), blocks(app, essay)) == ([("10:00", "12:00")], [("12:00", "14:00")])


# --- black box: two locks you made ----------------------------------------------------------------------------------


def test_two_locks_back_to_back_are_two_blocks_with_breathing_room(app: App) -> None:
    room(app, "15m")
    essay = task(app, 240, "essay")
    app.do("pin", id=essay, start=f"{DAY}T10:00", end=f"{DAY}T12:00", kind="locked")
    app.do("pin", id=essay, start=f"{DAY}T12:00", end=f"{DAY}T14:00", kind="locked")
    assert blocks(app, essay) == [("10:00", "12:00"), ("12:15", "14:00")]


def test_one_lock_is_one_block(app: App) -> None:
    room(app, "15m")
    essay = task(app, 240, "essay")
    app.do("pin", id=essay, start=f"{DAY}T10:00", end=f"{DAY}T14:00", kind="locked")
    assert blocks(app, essay) == [("10:00", "14:00")]


# --- glass box ------------------------------------------------------------------------------------------------------


def test_breathing_room_is_the_most_of_its_own_its_areas_and_its_kinds() -> None:
    spec = RuleSpec(type="buffer", name="buffer", params={"minutes": "10m", "by_area": {"Chem": "30m"},
                                                          "by_preset": {"Reading": "1h"}})  # fmt: skip
    room_of = breathing_room([spec])
    assert room_of(None, None) == 15  # rounded up to the grid's quarter hour
    assert room_of("Chem", None) == 30
    assert room_of("Chem", "Reading") == 60


def test_no_breathing_room_with_the_rule_off_or_gone() -> None:
    spec = RuleSpec(type="buffer", name="buffer", params={"minutes": "15m"}, enabled=False)
    assert breathing_room([spec])(None, None) == 0
    assert breathing_room([])(None, None) == 0
    assert breathing_room([RuleSpec(type="buffer", name="buffer", params={"minutes": "0m"})])(None, None) == 0
