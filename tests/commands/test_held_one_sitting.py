"""A class held for a to-do longer than the class keeps it for that to-do, the rest in another sitting (1 Dec, a
tester's notes, #6, and the user: "both events take longer than class time but one is getting scheduled over the other
anyway"). LING 1100 9:05-10:00, "Work through it", held for Final Presentations (2 h, one sitting); a call at 10:15.
Planned at 9:10, during the class, the one sitting couldn't run on past 10:15, so the engine let the hold go and Rubric
had 9:15-10:15. Whole system, a scratch Friday, Monday 30 Nov 2026."""

import json
import random
from pathlib import Path

import pytest

from friday.core.time import parse_local, parse_utc, to_local, to_utc
from friday.planner.service import replan
from tests.commands.helpers import TZ, App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now="2026-11-29T20:00", horizon_days=14)


def at(app: App, local: str) -> None:
    app.now_utc = to_utc(parse_local(local), TZ)


def spans(app: App, item: int) -> list[tuple[int, int]]:
    """The item's planned times, joined where one ends as the next begins, as local minutes since Monday 0:00."""
    plan = app.table("plans")[-1]["id"]
    out: list[list[int]] = []
    monday = to_utc(parse_local("2026-11-30T00:00"), TZ)
    for b in sorted(app.table("blocks"), key=lambda b: b["start_utc"]):
        if b["plan_id"] == plan and b["item_id"] == item:
            a, z = parse_utc(b["start_utc"]) - monday, parse_utc(b["end_utc"]) - monday
            if out and out[-1][1] == a:
                out[-1][1] = z
            else:
                out.append([a, z])
    return [(a, z) for a, z in out]


def clock(m: int) -> str:
    return f"{to_local(to_utc(parse_local('2026-11-30T00:00'), TZ) + m, TZ):%a %H:%M}"


def morning(app: App, minutes: int = 120, call: bool = True) -> dict[str, int]:
    ids = {}
    ids["class"] = app.do("add", title="LING 1100", when="fixed", start="2026-11-30T09:05", end="2026-11-30T10:00")[
        "item"
    ]["id"]
    if call:
        app.do("add", title="Call Allie", when="fixed", start="2026-11-30T10:15", end="2026-11-30T11:00")
    ids["fp"] = app.do("add", title="Final Presentations", duration_min=minutes, due="2026-12-04T17:00",
                       firmness="hard")["item"]["id"]  # fmt: skip
    ids["rubric"] = app.do("add", title="Rubric", duration_min=60, due="2026-11-30T23:59", firmness="hard")["item"][
        "id"
    ]
    app.do("event_choice", id=ids["class"], choice="through")
    app.do("event_hold", id=ids["class"], task_id=ids["fp"])
    return ids


CLASS = (9 * 60 + 15, 10 * 60)  # the class's whole quarter hours: 9:15-10:00


def in_class(span: tuple[int, int]) -> bool:
    return span[0] < CLASS[1] and span[1] > CLASS[0]


def test_the_testers_morning_the_class_is_final_presentations(app: App) -> None:
    ids = morning(app)
    assert next(i for i in app.table("items") if i["id"] == ids["fp"])["shape"] == "one_sitting"
    at(app, "2026-11-30T09:10")
    replan(app.conn, app.now_utc)
    fp = spans(app, ids["fp"])
    assert any(a <= CLASS[0] and z >= CLASS[1] for a, z in fp), [(clock(a), clock(z)) for a, z in fp]
    assert not [s for s in spans(app, ids["rubric"]) if in_class(s)], "Rubric took the class"
    assert not json.loads(app.table("plans")[-1]["report"])["notices"]
    assert sum(z - a for a, z in fp) == 120


def test_planned_the_night_before_too(app: App) -> None:
    ids = morning(app)
    replan(app.conn, app.now_utc)
    assert any(a <= CLASS[0] and z >= CLASS[1] for a, z in spans(app, ids["fp"]))
    assert not [s for s in spans(app, ids["rubric"]) if in_class(s)]


@pytest.mark.parametrize("minutes", [60, 90, 180, 240])
def test_any_length_past_the_class(app: App, minutes: int) -> None:
    ids = morning(app, minutes)
    at(app, "2026-11-30T09:10")
    replan(app.conn, app.now_utc)
    fp = spans(app, ids["fp"])
    assert any(a <= CLASS[0] and z >= CLASS[1] for a, z in fp)
    assert sum(z - a for a, z in fp) == minutes


def test_no_piece_shorter_than_the_class_s_part_or_the_rest(app: App) -> None:
    """2 h: 45 min in the class, the rest 75 min; no 15-minute crumbs (a one-sitting task's smallest piece is one
    quarter hour, so a plain split left crumbs)."""
    ids = morning(app, 120)
    at(app, "2026-11-30T09:10")
    replan(app.conn, app.now_utc)
    assert min(z - a for a, z in spans(app, ids["fp"])) >= 45


def test_with_room_after_the_class_it_may_run_on(app: App) -> None:
    """No call at 10:15: the class and right after it are both fine; the class is still its."""
    ids = morning(app, 120, call=False)
    at(app, "2026-11-30T09:10")
    replan(app.conn, app.now_utc)
    assert any(a <= CLASS[0] and z >= CLASS[1] for a, z in spans(app, ids["fp"]))


def test_a_to_do_shorter_than_the_class_stays_one_sitting_inside_it(app: App) -> None:
    ids = morning(app, 45)
    at(app, "2026-11-30T09:10")
    replan(app.conn, app.now_utc)
    assert spans(app, ids["fp"]) == [CLASS]


def test_one_sitting_with_no_class_held_stays_one_sitting(app: App) -> None:
    essay = app.do("add", title="Essay", duration_min=120, due="2026-12-04T17:00", firmness="hard")["item"]["id"]
    replan(app.conn, app.now_utc)
    assert len(spans(app, essay)) == 1


@pytest.mark.parametrize("seed", range(10))
def test_random_mornings_the_held_class_is_never_given_to_other_work(tmp_path: Path, seed: int) -> None:
    """Random class times and lengths, to-do lengths, an event soon after, and when the plan is made: the held to-do
    always has the class's whole quarter hours still ahead, and no other to-do is planned in them."""
    rng = random.Random(seed)
    app = new_app(tmp_path, now="2026-11-29T20:00", horizon_days=7)
    start = rng.choice([8 * 60, 8 * 60 + 5, 9 * 60 + 5, 10 * 60 + 10, 13 * 60 + 25])
    length = rng.choice([50, 55, 75, 110])
    hhmm = lambda m: f"2026-11-30T{m // 60:02d}:{m % 60:02d}"  # noqa: E731
    event = app.do("add", title="Class", when="fixed", start=hhmm(start), end=hhmm(start + length))["item"]["id"]
    if rng.random() < 0.7:
        gap = rng.choice([0, 15, 30])
        app.do("add", title="Call", when="fixed", start=hhmm(start + length + gap), end=hhmm(start + length + gap + 45))
    task = app.do("add", title="Held work", duration_min=rng.choice([60, 90, 120, 180, 240]), due="2026-12-04T17:00",
                  firmness="hard")["item"]["id"]  # fmt: skip
    other = app.do("add", title="Other work", duration_min=rng.choice([60, 120]), due="2026-11-30T23:59",
                   firmness="hard")["item"]["id"]  # fmt: skip
    if rng.random() < 0.6:
        app.do("event_choice", id=event, choice="through")
    app.do("event_hold", id=event, task_id=task)
    made = rng.choice([-600, 0, 5, 20])  # minutes after the class starts (the night before, at its start, during)
    at(app, hhmm(start + made) if made >= 0 else "2026-11-29T20:00")
    replan(app.conn, app.now_utc)
    now = app.now_utc - to_utc(parse_local("2026-11-30T00:00"), TZ)
    first = max(start + (-start) % 15, now + (-now) % 15)
    last = (start + length) - (start + length) % 15
    if last - first < 15:
        return  # nothing whole of the class is left
    held = spans(app, task)
    covered = sum(min(z, last) - max(a, first) for a, z in held if a < last and z > first)
    assert covered == last - first, (seed, [(clock(a), clock(z)) for a, z in held], clock(first), clock(last))
    assert not [s for s in spans(app, other) if s[0] < last and s[1] > first]
