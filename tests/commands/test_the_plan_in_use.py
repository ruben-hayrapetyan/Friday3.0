"""23 Dec, the audit: a plan between the time it's made and the next one. What a held event still needs once it has
begun, spacing you've since changed, what's called a change, two rule changes in a row, what's gone meanwhile, and the
quick placement you see until the replan lands."""

import json
from datetime import timedelta
from pathlib import Path

import pytest

from friday.core.db import connect
from friday.core.time import format_local, format_utc, parse_local, parse_utc, to_local, to_utc
from friday.planner import service
from friday.planner.learning import day_versions
from friday.planner.prepare import build_input
from friday.planner.service import MAX_PIN_CHECKS, plan_snapshot, replan, save_plan
from friday.planner.snapshot import take_snapshot
from friday.planner.store import current_plan, kv_get
from tests.commands.helpers import TZ, App, new_app
from tests.commands.test_series_spacing import laundry_ids, weekly_laundry


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=14)  # Monday 19 Oct 2026, 9am


def utc(local: str) -> int:
    return to_utc(parse_local(local), TZ)


def add(app: App, title: str, minutes: int, **fields) -> int:  # noqa: ANN003
    return app.do("add", title=title, duration_min=minutes, **fields)["item"]["id"]


def saved(app: App, item_id: int) -> list[tuple[str, str]]:
    """The current plan's stretches of an item, joined, in your time."""
    found = app.conn.execute(
        "SELECT start_utc, end_utc FROM blocks WHERE plan_id = ? AND item_id = ? ORDER BY start_utc",
        [current_plan(app.conn)["id"], item_id],
    ).fetchall()
    out: list[tuple[str, str]] = []
    for a, b in found:
        start, end = (format_local(to_local(parse_utc(t), TZ))[:16] for t in (a, b))
        out = [*out[:-1], (out[-1][0], end)] if out and out[-1][1] == start else [*out, (start, end)]
    return out


# --- a to-do held in an event, once the event has begun --------------------------------------------------------------


def doc_time(app: App, minutes: int = 120) -> int:
    doc = add(app, "Design doc", minutes, due="2026-10-23T17:00", shape="split")
    event = app.do("add", title="Doc time", when="fixed", start="2026-10-20T13:00", end="2026-10-20T16:00")["item"][
        "id"
    ]
    app.do("event_hold", id=event, task_id=doc)
    return doc


def test_a_held_to_do_ends_when_its_time_is_up_however_often_friday_replans(app: App) -> None:
    doc = doc_time(app)
    replan(app.conn, app.now_utc)
    assert saved(app, doc) == [("2026-10-20T13:00", "2026-10-20T15:00")]
    for at in ("13:40", "13:50", "14:20", "14:35", "14:50"):  # it was 3:30, then 4pm: 3 hours of a 2-hour to-do
        app.at(f"2026-10-20T{at}")
        replan(app.conn, app.now_utc)
        assert saved(app, doc) == [("2026-10-20T13:00", "2026-10-20T15:00")], at


def test_the_same_while_you_time_it(app: App) -> None:
    doc = doc_time(app)
    replan(app.conn, app.now_utc)
    app.at("2026-10-20T13:00").do("start", id=doc)
    for at, left in (("14:00", 60), ("14:05", 60), ("14:30", 30)):
        app.at(f"2026-10-20T{at}")
        problem = service.build_problem(build_input(take_snapshot(app.conn, app.now_utc)))
        assert problem.items[f"item:{doc}"].need * 15 <= left, at


def test_a_second_event_holds_what_the_first_leaves_counting_what_is_being_done(app: App) -> None:
    doc = doc_time(app, 240)  # 3 hours in the first, the last in the second
    second = app.do("add", title="More doc time", when="fixed", start="2026-10-21T13:00", end="2026-10-21T16:00")
    app.do("event_hold", id=second["item"]["id"], task_id=doc)
    app.at("2026-10-20T12:00")
    replan(app.conn, app.now_utc)
    whole = [("2026-10-20T13:00", "2026-10-20T16:00"), ("2026-10-21T13:00", "2026-10-21T14:00")]
    assert saved(app, doc) == whole
    app.at("2026-10-20T14:35")
    replan(app.conn, app.now_utc)
    assert saved(app, doc) == whole


def test_an_event_that_outlasts_the_to_do_held_in_it_keeps_the_time_after_it(app: App) -> None:
    """You're there to its end: other work began the minute it did, with no time to leave."""
    add(app, "Problem set", 600, due="2026-10-23T17:00", shape="split")
    doc = add(app, "Design doc", 60, due="2026-10-23T17:00")
    event = app.do("add", title="Seminar", when="fixed", start="2026-10-20T13:00", end="2026-10-20T16:00",
                   buffer_after_min=30)["item"]["id"]  # fmt: skip
    app.do("event_hold", id=event, task_id=doc)
    problem = service.build_problem(build_input(take_snapshot(app.conn, app.now_utc)))
    [other] = [i for i in problem.items.values() if i.title == "Problem set"]
    may = {int(problem.grid.start[s]) for s in other.allowed}
    assert not any(utc("2026-10-20T13:00") <= t < utc("2026-10-20T16:30") for t in may)
    assert utc("2026-10-20T16:30") in may


# --- spacing you've since changed ------------------------------------------------------------------------------------


@pytest.fixture
def two_spaced(tmp_path: Path) -> tuple[App, int]:
    """Weekly laundry kept a week apart, a trip over its next due, and daily stretching asked to be 3 days apart."""
    app = new_app(tmp_path, now="2026-11-02T09:00", horizon_days=14)
    app.do("series_spacing", id=weekly_laundry(app), days=7)
    app.do("add", text="Trip", when="fixed", start="2026-11-04T08:00", end="2026-11-09T23:59")
    stretch = app.do("series_add", title="Stretch", every="day", duration_min=60, start_date="2026-11-02")["id"]
    app.do("series_spacing", id=stretch, days=3)
    replan(app.conn, app.now_utc)
    kept = json.loads(current_plan(app.conn)["report"])["spacing"]
    assert kept["closer"]  # times brought closer than asked: what the page then looked up
    return app, stretch


def test_taking_a_gap_off_leaves_now_and_the_quick_placement_working(two_spaced: tuple[App, int]) -> None:
    app, stretch = two_spaced
    app.do("series_spacing", id=stretch, days=None)
    app.do("now")  # it raised a KeyError until the next plan landed
    assert service.placement(app.conn, app.now_utc, 1, set()) is not None


def test_giving_one_spaced_time_a_fixed_time_does_too(two_spaced: tuple[App, int]) -> None:
    app, _ = two_spaced
    for item in sorted(laundry_ids(app))[:2]:
        app.do("edit", id=item, when="fixed", start="2026-11-12T10:00", end="2026-11-12T11:00")
        app.do("now")


# --- what's called a change ------------------------------------------------------------------------------------------


def moved(app: App) -> list[dict]:
    return json.loads(current_plan(app.conn)["report"])["changes"]["moved"]


def test_the_block_youre_in_the_middle_of_isnt_said_to_move(app: App) -> None:
    essay = add(app, "Essay", 180, due="2026-10-19T12:00", firmness="hard")
    replan(app.conn, app.now_utc)
    assert saved(app, essay) == [("2026-10-19T09:00", "2026-10-19T12:00")]
    app.at("2026-10-19T09:50")
    add(app, "Call mom", 15, due="2026-10-22T17:00")
    replan(app.conn, app.now_utc)
    assert saved(app, essay)[-1][1] == "2026-10-19T12:00"
    assert [c for c in moved(app) if c["item_id"] == essay] == []  # it was "9am → 10am"


def test_a_block_that_ends_sooner_or_goes_elsewhere_still_is(app: App) -> None:
    essay = add(app, "Essay", 180, due="2026-10-19T17:00", firmness="hard", shape="split")
    app.do("pin", id=essay, start="2026-10-19T09:00", end="2026-10-19T12:00", kind="locked")
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T09:50")
    app.do("unpin", id=essay)
    app.do("add", title="Call", when="fixed", start="2026-10-19T10:30", end="2026-10-19T12:30")
    replan(app.conn, app.now_utc)
    [change] = [c for c in moved(app) if c["item_id"] == essay]
    assert change["before"][0][0] == format_utc(utc("2026-10-19T10:00"))  # from here on, as the new plan begins


# --- two versions of tomorrow ----------------------------------------------------------------------------------------


def test_the_first_version_of_tomorrow_is_your_plans_own(app: App) -> None:
    paper = add(app, "Term paper", 20 * 60, due="2026-11-30T23:59", firmness="hard")
    replan(app.conn, app.now_utc)
    tomorrow = parse_local("2026-10-20T00:00").date()
    planned = sum(
        parse_utc(b[1] + "Z") - parse_utc(b[0] + "Z") for b in saved(app, paper) if b[0].startswith("2026-10-20")
    )
    first = day_versions(take_snapshot(app.conn, app.now_utc), tomorrow, n=0)[0]
    shown = sum(parse_utc(b["end"] + "Z") - parse_utc(b["start"] + "Z") for b in first.blocks)
    assert shown <= planned + 120  # its share of the week, where the paper filled the day from 7:30 to 5:30


# --- two changes in a row, and what's gone meanwhile -----------------------------------------------------------------


def test_a_rule_changed_while_another_is_planned_for_keeps_its_loosened_replan(app: App) -> None:
    add(app, "Essay", 120, due="2026-10-22T17:00")
    replan(app.conn, app.now_utc)
    app.do("rule_add", text="no work before 10am")
    snapshot = take_snapshot(app.conn, app.now_utc)
    assert snapshot.next_stability is not None
    made = plan_snapshot(snapshot, warm=True)
    app.do("rule_add", text="no work before 3pm")  # as the first one's plan is about to be saved
    assert save_plan(app.conn, snapshot, made, "rules") is not None
    assert take_snapshot(app.conn, app.now_utc).next_stability == snapshot.next_stability  # it was gone


def test_with_nothing_changed_meanwhile_the_loosening_is_used_once(app: App) -> None:
    app.do("rule_add", text="no work before 10am")
    replan(app.conn, app.now_utc)
    assert take_snapshot(app.conn, app.now_utc).next_stability is None


def test_a_fresh_start_asked_for_meanwhile_is_kept_too(app: App) -> None:
    add(app, "Essay", 120, due="2026-10-22T17:00")
    ask = lambda: app.conn.execute(  # noqa: E731
        "INSERT INTO kv (user_id, key, value) VALUES (1, 'next_cold', 'true') ON CONFLICT DO UPDATE SET value = 'true'"
    )
    ask()
    snapshot = take_snapshot(app.conn, app.now_utc)
    made = plan_snapshot(snapshot, warm=False)
    app.do("rule_add", text="no work before 3pm")
    save_plan(app.conn, snapshot, made, "rules")
    assert take_snapshot(app.conn, app.now_utc).cold_once
    replan(app.conn, app.now_utc)
    assert not take_snapshot(app.conn, app.now_utc).cold_once


def test_what_was_late_and_is_gone_isnt_remembered_as_planned_late(app: App) -> None:
    essay = add(app, "Essay", 600, due="2026-10-19T12:00", firmness="hard")
    command = app.results[-1].command_id
    snapshot = take_snapshot(app.conn, app.now_utc)
    made = plan_snapshot(snapshot, warm=False)
    assert made.report["late_hours"].get(essay)
    app.do("undo", command_id=command)
    save_plan(app.conn, snapshot, made, "test")
    assert str(essay) not in (kv_get(app.conn, "planned_late", {}) or {})
    assert str(essay) not in json.loads(current_plan(app.conn)["report"])["late_hours"]


# --- the quick placement ---------------------------------------------------------------------------------------------


def second_week(app: App) -> dict[str, int]:
    """A 15-minute and a 45-minute to-do nine days ahead, where a slot is half an hour."""
    when = dict(release="2026-10-28T08:00", due="2026-10-28T20:00", firmness="hard")
    ids = {"Email": add(app, "Email the registrar", 15, **when), "Call": add(app, "Call home", 45, **when)}
    replan(app.conn, app.now_utc)
    return ids


def shown(app: App, item_id: int) -> list[tuple[str, str]]:
    plan = app.do("plan", start="2026-10-19T00:00", end="2026-11-02T00:00")
    return [(b["start"][:16], b["end"][:16]) for b in plan["blocks"] if b["item_id"] == item_id]


def quick(app: App, *changed: int, **moved_from) -> list | None:  # noqa: ANN003
    return service.provisional(app.conn, app.now_utc, 1, set(changed), **moved_from)


def test_a_change_leaves_the_second_weeks_short_blocks_where_they_are(app: App) -> None:
    ids = second_week(app)
    before = {title: shown(app, i) for title, i in ids.items()}
    assert [parse_local(b) - parse_local(a) for a, b in before["Email"]] == [timedelta(minutes=15)]
    assert [parse_local(b) - parse_local(a) for a, b in before["Call"]] == [timedelta(minutes=45)]
    quick(app, add(app, "Buy milk", 30, due="2026-10-21T17:00"))
    assert {title: shown(app, i) for title, i in ids.items()} == before


@pytest.mark.parametrize("title", ["Email", "Call"])
def test_try_elsewhere_offers_the_second_weeks_short_blocks_at_their_own_length(app: App, title: str) -> None:
    item = second_week(app)[title]
    [(start, end)] = shown(app, item)
    answer = app.do("why_not", key=f"T{item}@{start}")
    assert answer["to_start"] and answer["to_start"][:16] != start
    length = parse_local(answer["to_end"][:16]) - parse_local(answer["to_start"][:16])
    assert length == parse_local(end) - parse_local(start)


def test_a_moved_block_stays_put_through_a_change_that_places_nothing(app: App) -> None:
    essay = add(app, "Essay", 60, due="2026-10-19T20:00", firmness="hard")
    replan(app.conn, app.now_utc)
    [(start, end)] = shown(app, essay)
    app.do("pin", id=essay, start="2026-10-19T15:00", end="2026-10-19T16:00", kind="preferred")
    quick(app, essay, moved_from={essay: [(utc(start), utc(end))]})
    assert shown(app, essay) == [("2026-10-19T15:00", "2026-10-19T16:00")]
    quiz = add(app, "Quiz", 30, due="2026-10-22T17:00")  # a sync's or a job's: no quick placement of its own
    assert shown(app, essay) == [("2026-10-19T15:00", "2026-10-19T16:00")]  # it went back to 9am until the replan
    plan = app.do("plan")
    assert plan["provisional"] and plan["generation"] < app.do("status")["generation"]  # what it's of, not newer
    assert quiz
    replan(app.conn, app.now_utc)
    assert not app.do("plan")["provisional"]


def test_a_far_off_paper_first_shows_as_one_sitting(app: App) -> None:
    paper = add(app, "Term paper", 20 * 60, due="2026-11-30T23:59", firmness="hard")
    quick(app, paper)
    minutes = sum((parse_local(b) - parse_local(a)).total_seconds() / 60 for a, b in shown(app, paper))
    assert 0 < minutes <= 120  # it was Monday 10-7, Tuesday 7:30-5:30 and Wednesday morning


def test_work_due_in_the_plans_days_or_one_sitting_shows_whole(app: App) -> None:
    essay = add(app, "Essay", 5 * 60, due="2026-10-23T17:00", firmness="hard", shape="split")
    exam = add(app, "Mock exam", 3 * 60, due="2026-11-30T23:59", shape="one_sitting")
    quick(app, essay, exam)
    for item, hours in ((essay, 5), (exam, 3)):
        assert sum((parse_local(b) - parse_local(a)).total_seconds() / 3600 for a, b in shown(app, item)) == hours


# --- which lock is asked about ---------------------------------------------------------------------------------------


def test_the_lock_behind_late_work_is_found_among_many(app: App) -> None:
    """Only the ten oldest locks were tried, so the one you'd just made was never named."""
    for n in range(MAX_PIN_CHECKS + 2):
        weekly = add(app, f"Weekly {n}", 30, due="2026-10-31T17:00")
        day = 21 + n % 9
        app.do("pin", id=weekly, start=f"2026-10-{day}T{8 + n // 9 * 4:02d}:00", kind="locked")
    report = add(app, "Report", 6 * 60, due="2026-10-19T20:00", firmness="hard")
    reading = add(app, "Reading day", 9 * 60, due="2026-10-30T17:00", shape="split")
    app.do("pin", id=reading, start="2026-10-19T10:00", end="2026-10-19T19:00", kind="locked")
    replan(app.conn, app.now_utc)
    plan = json.loads(current_plan(app.conn)["report"])
    assert plan["late_hours"].get(str(report))
    assert [c["title"] for c in plan.get("conflicts", [])] == ["Reading day"]


def test_a_lock_that_makes_work_late_whatever_the_plan_is_still_asked_about(app: App) -> None:
    """Work late whatever the plan counts a tenth beside work that needn't be (25 Dec). With the lock both of these are;
    without it only one is late, by less, at its whole price: weighed so, letting go looked worse than the lock."""
    first = add(app, "Lab report", 5 * 60, due="2026-10-19T20:00", firmness="hard", shape="split")
    second = add(app, "Problem set", 5 * 60, due="2026-10-19T20:00", firmness="hard", shape="split")
    add(app, "Worksheet", 60, due="2026-10-23T20:00", firmness="hard")
    reading = add(app, "Reading day", 9 * 60, due="2026-10-30T17:00", shape="split")
    app.do("pin", id=reading, start="2026-10-19T10:00", end="2026-10-19T19:00", kind="locked")
    replan(app.conn, app.now_utc)
    plan = json.loads(current_plan(app.conn)["report"])
    assert plan["late_hours"].keys() == {str(first), str(second)}
    assert [c["title"] for c in plan.get("conflicts", [])] == ["Reading day"]


# --- before Friday is set up -----------------------------------------------------------------------------------------


def test_before_a_time_zone_is_set_a_change_places_nothing_and_breaks_nothing(tmp_path: Path) -> None:
    """What's done today is read in your time zone; there's none until the first run's questions are answered. Changing
    a setting asks for a plan all the same."""
    conn = connect(tmp_path / "friday.db")
    now = utc("2026-10-19T09:00")
    App(conn, now).do("settings_set", key="clock", value="24h")
    assert take_snapshot(conn, now).settings["time"].timezone is None
    assert service.provisional(conn, now, 1, set()) is None
