"""What waits for what, followed to the end (23 Dec, the audit). Whole system, a scratch Friday on Monday 19 Oct 2026,
9am. Each case is a wait the plan dropped, stopped short of, or held with no reason said:

- what waits for something that runs by itself (laundry) was planned a quarter hour after it starts, not once it's over;
- a step locked in place pulled nothing before it forward, only a wait you set by hand did, and only one link back;
- work past the last day your rule gives it held up what waits for it, and neither said why;
- a to-do behind a loop of waits said nothing when it was added before the one it waits for;
- with "Short term before long term" on, a weekly goal held long-term work up week after week, and a lock on long-term
  work asked you to remove waits you never set;
- a lock in the plan's second week was said to come before work that's done days earlier."""

from datetime import timedelta
from pathlib import Path

import pytest

from friday.core.time import format_local, parse_local
from friday.planner.build import build_problem
from friday.planner.prepare import build_input
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from tests.commands.helpers import TZ, App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=14)


def add(app: App, title: str, minutes: int = 60, **fields) -> int:  # noqa: ANN003
    return app.do("add", title=title, duration_min=minutes, **fields)["item"]["id"]


def blocks(app: App, item_id: int) -> list[tuple[str, str]]:
    plan = app.do("plan", start="2026-10-19T00:00", end="2026-11-20T00:00")
    return [(b["start"], b["end"]) for b in plan["blocks"] if b["item_id"] == item_id]


def planned(app: App, item_id: int) -> list[tuple[str, str]]:
    replan(app.conn, app.now_utc)
    return blocks(app, item_id)


def later(local: str, minutes: int) -> str:
    return format_local(parse_local(local) + timedelta(minutes=minutes))


def lock_notices(app: App) -> list[str]:
    return [n for n in app.do("status")["notices"] if "comes before" in n]


# --- something that runs by itself -----------------------------------------------------------------------------------


def laundry_and_folding(app: App, **wait) -> tuple[int, int]:  # noqa: ANN003
    laundry = add(app, "Laundry", 120, background=True, due="2026-10-19T17:00", firmness="hard")
    fold = add(app, "Fold clothes", 30, due="2026-10-19T21:00", firmness="hard")
    app.do("depend", item_id=fold, depends_on_id=laundry, **wait)
    return laundry, fold


def test_what_waits_for_the_laundry_waits_until_it_is_over(app: App) -> None:
    laundry, fold = laundry_and_folding(app)
    [(start, end)] = planned(app, laundry)
    assert end == later(start, 120)
    assert blocks(app, fold)[0][0] >= end


def test_a_wait_of_your_own_after_it_counts_from_its_end(app: App) -> None:
    laundry, fold = laundry_and_folding(app, lag_min=30)
    [(_, end)] = planned(app, laundry)
    assert blocks(app, fold)[0][0] >= later(end, 30)


def test_a_wait_for_half_of_it_waits_for_half_its_run(app: App) -> None:
    laundry, fold = laundry_and_folding(app, fraction=0.5)
    [(start, end)] = planned(app, laundry)
    assert later(start, 60) <= blocks(app, fold)[0][0] < end


def started_at_920(app: App, laundry: int, how: str) -> None:
    app.at("2026-10-19T09:20")
    if how == "timing":
        app.do("start", id=laundry)
        app.at("2026-10-19T09:40")
    elif how == "timed":
        app.do("start", id=laundry)
        app.at("2026-10-19T09:36")
        app.do("stop")
        app.at("2026-10-19T09:40")
    else:
        app.at("2026-10-19T09:40")
        app.do("log", id=laundry, start="2026-10-19T09:20", end="2026-10-19T09:35")


@pytest.mark.parametrize("how", ["timing", "timed", "logged"])
def test_once_started_it_still_holds_what_waits_until_it_is_over(app: App, how: str) -> None:
    laundry, fold = laundry_and_folding(app)
    started_at_920(app, laundry, how)
    assert planned(app, fold)[0][0] >= "2026-10-19T11:15"  # it was: 9:45


def test_a_start_you_didnt_time_holds_it_too(app: App) -> None:
    laundry, fold = laundry_and_folding(app)
    [(start, end)] = planned(app, laundry)
    app.at(format_local(parse_local(start) + timedelta(minutes=40)))  # its block began 40 minutes ago
    assert planned(app, fold)[0][0] >= end


def test_marked_done_it_holds_nothing(app: App) -> None:
    laundry, fold = laundry_and_folding(app)
    started_at_920(app, laundry, "logged")
    app.do("done", id=laundry)
    assert planned(app, fold)[0][0] < "2026-10-19T11:00"


def test_a_step_after_one_that_runs_by_itself_waits_too_started_or_not(app: App) -> None:
    pid = add(app, "Bake sale", preset="Project", due="2026-10-23T17:00")
    dough = add(app, "Mix the dough", 30, parent_id=pid)
    rise = add(app, "Let it rise", 180, parent_id=pid, background=True)
    bake = add(app, "Bake it", 45, parent_id=pid)
    [(start, end)] = planned(app, rise)
    assert start >= blocks(app, dough)[-1][1] and blocks(app, bake)[0][0] >= end
    app.at("2026-10-19T09:40")
    app.do("log", id=rise, start="2026-10-19T09:20", end="2026-10-19T09:35")
    assert planned(app, bake)[0][0] >= "2026-10-19T12:20"
    assert blocks(app, bake)[0][0] >= blocks(app, dough)[-1][1]  # and the dough above it, still to do


def test_what_waits_for_a_whole_project_waits_for_what_runs_in_it(app: App) -> None:
    pid = add(app, "Wash day", preset="Project", due="2026-10-23T17:00")
    laundry = add(app, "Laundry", 120, parent_id=pid, background=True)
    pack = add(app, "Pack", 30, due="2026-10-23T17:00", firmness="hard")
    app.do("depend", item_id=pack, depends_on_id=pid)
    app.at("2026-10-19T09:40")
    app.do("log", id=laundry, start="2026-10-19T09:20", end="2026-10-19T09:35")
    assert planned(app, pack)[0][0] >= "2026-10-19T11:20"


# --- a lock pulls everything before it -------------------------------------------------------------------------------


def busy_week(app: App) -> None:
    """Weeks of work with later dues, which Friday would start first."""
    for n in range(4):
        add(app, f"Essay {n}", 8 * 60, due=f"2026-10-2{3 + n}T17:00", firmness="hard")


def test_the_steps_before_a_locked_one_are_planned_before_it(app: App) -> None:
    busy_week(app)
    pid = add(app, "Poster", preset="Project", due="2026-10-31T17:00")
    steps = [add(app, title, minutes, parent_id=pid) for title, minutes in (("Outline", 120), ("Draw", 180))]
    print_it = add(app, "Print", 60, parent_id=pid)
    app.do("pin", id=print_it, start="2026-10-21T19:00", kind="locked")
    assert planned(app, print_it)[0][0] == "2026-10-21T19:00"
    for step in steps:
        assert blocks(app, step)[-1][1] <= "2026-10-21T19:00", blocks(app, step)
    assert lock_notices(app) == []


def test_waits_you_set_are_pulled_all_the_way_back(app: App) -> None:
    busy_week(app)
    first, then = add(app, "Interview", 180), add(app, "Transcript", 120)
    slides = add(app, "Slides", 60, due="2026-10-30T17:00")
    app.do("depend", item_id=then, depends_on_id=first)
    app.do("depend", item_id=slides, depends_on_id=then)
    app.do("pin", id=slides, start="2026-10-21T19:00", kind="locked")
    problem = build_problem(build_input(take_snapshot(app.conn, app.now_utc)))
    by, before = problem.items[f"item:{then}"].due_utc, problem.items[f"item:{first}"].due_utc
    assert by is not None and before is not None and by - before == 120  # the transcript needs its two hours after
    replan(app.conn, app.now_utc)
    assert blocks(app, first)[-1][1] <= blocks(app, then)[0][0] <= blocks(app, then)[-1][1] <= "2026-10-21T19:00"


def test_a_due_of_its_own_before_the_lock_stands(app: App) -> None:
    first = add(app, "Outline", 60, due="2026-10-20T12:00", firmness="hard")
    then = add(app, "Draft", 60, due="2026-10-30T17:00")
    app.do("depend", item_id=then, depends_on_id=first)
    app.do("pin", id=then, start="2026-10-21T19:00", kind="locked")
    problem = build_problem(build_input(take_snapshot(app.conn, app.now_utc)))
    assert format(problem.items[f"item:{first}"].due_utc) == format(app_utc("2026-10-20T12:00"))


def app_utc(local: str) -> int:
    from friday.core.time import to_utc

    return to_utc(parse_local(local), TZ)


def test_what_a_locked_one_waits_for_isnt_put_off_until_after_an_exam(app: App) -> None:
    """Exam focus has another course's work wait until the exam's over, but not work due before: here by the lock."""
    app.do("rule_add", text="focus on exams 3 days before")
    app.do("add", title="Biology Exam", when="fixed", start="2026-10-21T10:00", end="2026-10-21T12:00")
    first = add(app, "Outline", 60, preset="Assignment", due="2026-10-30T17:00", firmness="hard")
    then = add(app, "Draft", 60, preset="Assignment", due="2026-10-30T17:00", firmness="hard")
    app.do("depend", item_id=then, depends_on_id=first)
    app.do("pin", id=then, start="2026-10-20T19:00", kind="locked")
    assert planned(app, first)[-1][1] <= "2026-10-20T19:00"


def test_a_lock_in_the_second_week_after_what_it_waits_on_is_not_warned_about(app: App) -> None:
    """Past the first week a slot is half an hour: two hours are four slots, counted against eight quarter hours."""
    research = add(app, "Research", 120, release="2026-10-28T08:00", due="2026-10-28T20:00", firmness="hard")
    slides = add(app, "Slides", 60, due="2026-10-30T17:00")
    app.do("depend", item_id=slides, depends_on_id=research)
    app.do("pin", id=slides, start="2026-10-29T15:00", kind="locked")
    assert planned(app, research)[-1][1] <= "2026-10-28T20:00"
    assert lock_notices(app) == []


def test_a_lock_in_the_second_week_before_what_it_waits_on_still_is(app: App) -> None:
    research = add(app, "Research", 120, release="2026-10-29T17:00", due="2026-10-29T22:00", firmness="hard")
    slides = add(app, "Slides", 60, due="2026-10-30T17:00")
    app.do("depend", item_id=slides, depends_on_id=research)
    app.do("pin", id=slides, start="2026-10-29T15:00", kind="locked")
    assert planned(app, slides)[0][0] == "2026-10-29T15:00"
    assert len(lock_notices(app)) == 1


# --- short term before long term -------------------------------------------------------------------------------------


@pytest.fixture
def short_first(app: App) -> App:
    app.do("settings_set", key="short_term_first", value=True)
    return app


def test_a_weekly_goal_doesnt_hold_long_term_work_up(short_first: App) -> None:
    app = short_first
    app.do("settings_set", key="time", value={"timezone": TZ, "horizon_days": 7})  # the goal's own week
    app.do("add", title="Guitar", preset="Goal", amount="target", target_min=600, release="2026-10-19T04:00",
           due="2026-10-26T04:00")  # fmt: skip
    novel = add(app, "Novel", 120, long_term=True)
    problem = build_problem(build_input(take_snapshot(app.conn, app.now_utc)))
    assert problem.items[f"item:{novel}"].depends_on == ()
    assert planned(app, novel)  # it had no time at all, week after week


def test_this_weeks_short_work_still_goes_first(short_first: App) -> None:
    app = short_first
    sheet = add(app, "Physics HW", 180, due="2026-10-22T17:00", firmness="hard")
    novel = add(app, "Novel", 120, long_term=True)
    assert planned(app, novel)[0][0] >= blocks(app, sheet)[-1][1]


def test_locking_long_term_work_asks_nothing_about_waits_you_never_set(short_first: App) -> None:
    app = short_first
    for title in ("Physics HW", "Essay draft", "Chem lab"):
        add(app, title, 6 * 60, due="2026-10-23T17:00", firmness="hard")
    novel = add(app, "Novel", 60, long_term=True)
    app.do("pin", id=novel, start="2026-10-20T19:00", kind="locked")
    assert planned(app, novel)[0][0] == "2026-10-20T19:00"
    assert lock_notices(app) == []


# --- held back, and why ----------------------------------------------------------------------------------------------


def past_its_last_day(app: App) -> int:
    app.do("rule_add", text="If math homework becomes overdue, it must be done before sunday")
    homework = add(app, "Math homework 5", 60, preset="Assignment", due="2026-10-13T17:00")
    app.now_utc += 60
    return homework


def note(app: App, item_id: int) -> str | None:
    return app.do("item", id=item_id)["note"]


def test_work_past_its_rules_last_day_says_so_and_so_does_what_waits_for_it(app: App) -> None:
    homework = past_its_last_day(app)
    submit = add(app, "Submit it", 30, due="2026-10-23T17:00")
    app.do("depend", item_id=submit, depends_on_id=homework)
    assert planned(app, homework) == [] and blocks(app, submit) == []
    assert note(app, homework) == "Its last day under your rule has passed"
    assert note(app, submit) == "Waits for “Math homework 5”, which is past its last day under your rule"


def test_work_with_no_room_before_its_rules_last_day_says_that(app: App) -> None:
    app.do("rule_add", text="If math homework becomes overdue, it must be done before wednesday")
    homework = add(app, "Math homework 5", 60, preset="Assignment", due="2026-10-18T17:00")
    app.do("add", title="Field trip", when="fixed", start="2026-10-19T09:00", end="2026-10-21T12:00")
    assert planned(app, homework) == []
    assert note(app, homework) == "No room before the last day your rule gives it"


def test_long_term_work_doesnt_wait_for_work_that_can_no_longer_be_planned(short_first: App) -> None:
    app = short_first
    past_its_last_day(app)
    novel = add(app, "Novel", 120, long_term=True)
    assert planned(app, novel) and note(app, novel) is None


@pytest.mark.parametrize("first", ["A", "B"])
def test_everything_behind_a_loop_says_what_it_waits_for_whichever_came_first(app: App, first: str) -> None:
    pid = add(app, "Grant", preset="Project", due="2026-11-14T17:00")
    order = (first, "B" if first == "A" else "A")
    ids = {title: add(app, title, 60, due="2026-10-23T17:00", firmness="hard") for title in order}
    budget = add(app, "Grant budget", 60, parent_id=pid, due="2026-10-23T17:00", firmness="hard")
    letter = add(app, "Cover letter", 60, due="2026-10-23T17:00", firmness="hard")
    for item, source in ((letter, pid), (budget, letter), (ids["B"], letter), (ids["A"], ids["B"])):
        app.do("depend", item_id=item, depends_on_id=source)
    replan(app.conn, app.now_utc)
    waits = {i["title"]: i["waits_for"] for i in app.do("status")["late_items"]}
    assert waits["A"] == waits["B"] is not None


# --- 24 Dec, the audit: a step's due is its project's, for what goes first too ---------------------------------------


def waits_of(app: App, item_id: int) -> list[tuple[str, str]]:
    item = build_problem(build_input(take_snapshot(app.conn, app.now_utc))).items[f"item:{item_id}"]
    return [(d.key, d.why) for d in item.depends_on]


@pytest.mark.parametrize("own", [False, True], ids=["the project's due", "a due of its own"])
def test_long_term_work_waits_for_a_projects_steps_due_this_week(short_first: App, own: bool) -> None:
    app = short_first
    due = {"due": "2026-10-21T17:00"}
    bio = add(app, "Bio project", 60, preset="Project", firmness="hard", **due)
    steps = [add(app, t, 180, parent_id=bio, **(due if own else {})) for t in ("Read", "Write")]
    piano = add(app, "Learn piano theory", 300, long_term=True, preset="Assignment")
    assert waits_of(app, piano) == [(f"item:{s}", "short_term") for s in steps]


@pytest.mark.parametrize("own", [False, True], ids=["the project's due", "a due of its own"])
def test_a_long_term_step_due_this_week_waits_for_nothing(short_first: App, own: bool) -> None:
    """Due Wednesday through its project, it waited for 34 hours of an essay due Friday and came out 21 hours late."""
    app = short_first
    due = {"due": "2026-10-21T17:00"}
    thesis = add(app, "Thesis chapter", 60, preset="Project", firmness="hard", long_term=True, **due)
    draft = add(app, "Draft", 180, parent_id=thesis, long_term=True, **(due if own else {}))
    add(app, "Essay", 34 * 60, due="2026-10-23T17:00", firmness="hard", preset="Assignment")
    assert waits_of(app, draft) == []
    assert planned(app, draft)[-1][1] <= "2026-10-21T17:00"
