"""An event's time held for a to-do is said as the event's, never as "your lock", and when the to-do can't be there
because it waits for work not done by then, the event says what it waits for (1 Dec, a tester's notes: LING 1100 at
9:05, "Work through it", was for Final Presentations; Rubric took its time and the panel said only "Not planned here:
Friday has it Mon 9:15pm", while the plan's notices said "A lock on Final Presentations couldn't be kept and became a
preferred pin": the tester had locked nothing). Whole system, a scratch Friday; Monday 30 Nov 2026."""

import json
import random
from pathlib import Path

import pytest

from friday.core.time import parse_local, to_utc
from friday.planner.service import replan
from tests.commands.helpers import TZ, App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now="2026-11-29T20:00", horizon_days=14)


def at(app: App, local: str) -> None:
    app.now_utc = to_utc(parse_local(local), TZ)


def notices(app: App) -> list[str]:
    return json.loads(app.table("plans")[-1]["report"])["notices"]


def holds(app: App, title: str) -> dict:
    [found] = [i for i in app.table("items") if i["title"] == title]
    return app.do("item", id=found["id"])["item"]["holds"]


def essay(app: App, draft_due: str = "2026-11-28T17:00", presentations_min: int = 60) -> dict[str, int]:
    """The tester's LING Final Essay: a late first draft, then Rubric, then Final Presentations, each waiting for the
    step above; LING 1100 on Monday 9:05-10:00, worked through, held for Final Presentations."""
    project = app.do("add", title="LING Final Essay", preset="Project", due="2026-12-11T17:00", duration_min=60)
    pid = project["item"]["id"]
    ids = {"project": pid}
    for title, due, minutes in (
        ("Partial first draft", draft_due, 180),
        ("Rubric", "2026-11-30T17:00", 60),
        ("Final Presentations", "2026-12-04T17:00", presentations_min),
    ):
        ids[title] = app.do("add", title=title, parent_id=pid, due=due, duration_min=minutes, firmness="hard")["item"][
            "id"
        ]
    ids["LING 1100"] = app.do("add", title="LING 1100", when="fixed", start="2026-11-30T09:05", end="2026-11-30T10:00")[
        "item"
    ]["id"]
    app.do("event_choice", id=ids["LING 1100"], choice="through")
    app.do("event_hold", id=ids["LING 1100"], task_id=ids["Final Presentations"])
    return ids


def test_the_testers_case_the_class_keeps_its_task_and_says_the_order_in_its_name(app: App) -> None:
    """At 9:10, the draft late: the class keeps Final Presentations (tests/commands/test_held_one_sitting.py), before
    Rubric is done, and the plan says so as the class's, not as a lock."""
    essay(app)
    at(app, "2026-11-30T09:10")  # the class under way, the draft still late
    replan(app.conn, app.now_utc)
    held = holds(app, "LING 1100")
    assert held["here"] == ["2026-11-30T09:15", "2026-11-30T10:00"]
    said = notices(app)
    assert not [n for n in said if "lock" in n.lower()], said
    why = (
        "LING 1100's time for Final Presentations (Mon 9:15am) comes before Rubric is done, and Final Presentations "
        "waits for Rubric"
    )
    assert why in said, said


def test_the_screenshot_rubric_no_longer_takes_the_class(app: App) -> None:
    """The tester's screenshot: the draft done, at 9:10 Rubric had 9:15-10:15, over the class held for Final
    Presentations. Now the class is Final Presentations'."""
    ids = essay(app)
    app.do("done", id=ids["Partial first draft"])
    at(app, "2026-11-30T09:10")
    replan(app.conn, app.now_utc)
    assert "here" in holds(app, "LING 1100")
    plan = app.table("plans")[-1]["id"]
    rubric = [b for b in app.table("blocks") if b["plan_id"] == plan and b["item_id"] == ids["Rubric"]]
    assert not [b for b in rubric if b["start_utc"] < "2026-11-30T15:00Z" and b["end_utc"] > "2026-11-30T14:15Z"]


def test_a_hold_that_can_t_be_kept_says_what_its_task_waits_for(app: App) -> None:
    """The class during another event you go to: its time can't be the task's, and the class says where the task is
    and, Rubric not done by the class, that it waits for Rubric."""
    essay(app)
    lab = app.do("add", title="Chem lab", when="fixed", start="2026-11-30T09:00", end="2026-11-30T10:00")["item"]
    app.do("event_choice", id=lab["id"], choice="going")
    [ling] = [i for i in app.table("items") if i["title"] == "LING 1100"]
    app.do("event_choice", id=ling["id"], choice="going")
    app.do(
        "event_hold",
        id=ling["id"],
        task_id=next(i["id"] for i in app.table("items") if i["title"] == "Final Presentations"),
    )
    at(app, "2026-11-30T09:10")
    replan(app.conn, app.now_utc)
    held = holds(app, "LING 1100")
    assert "here" not in held
    assert held.get("waits") == "Rubric", held
    assert not [n for n in notices(app) if "lock" in n.lower()], notices(app)


def test_with_time_for_what_it_waits_on_the_task_is_in_the_class_and_nothing_waits(app: App) -> None:
    """The night before, the draft and Rubric fit before the class: Final Presentations is in it, no reason given."""
    essay(app)
    replan(app.conn, app.now_utc)
    held = holds(app, "LING 1100")
    assert "here" in held and "waits" not in held
    assert not [n for n in notices(app) if "lock" in n.lower()]


def test_a_task_that_doesn_t_wait_says_no_reason(app: App) -> None:
    """Made "doesn't wait", Final Presentations is in the class at 9:10 however late the draft is."""
    ids = essay(app)
    app.do("step_any_time", id=ids["Final Presentations"], any_time=True)
    at(app, "2026-11-30T09:10")
    replan(app.conn, app.now_utc)
    held = holds(app, "LING 1100")
    assert "waits" not in held


def test_a_to_do_it_waits_on_by_hand_is_named_too(app: App) -> None:
    """Not a project's step: a to-do made to wait for another ("depend") is said the same way."""
    report = app.do("add", title="Lab report", duration_min=240, due="2026-11-30T23:00", firmness="hard")["item"]["id"]
    talk = app.do("add", title="Lab talk", duration_min=60, due="2026-12-04T17:00", firmness="hard")["item"]["id"]
    app.do("depend", item_id=talk, depends_on_id=report)
    lab = app.do("add", title="CHEM 2090", when="fixed", start="2026-11-30T09:05", end="2026-11-30T10:00")["item"]
    app.do("event_choice", id=lab["id"], choice="through")
    app.do("event_hold", id=lab["id"], task_id=talk)
    at(app, "2026-11-30T09:10")
    replan(app.conn, app.now_utc)
    said = notices(app)
    assert (
        "CHEM 2090's time for Lab talk (Mon 9:15am) comes before Lab report is done, and Lab talk waits for Lab "
        "report" in said
    ), said


def test_a_held_class_during_another_event_is_said_as_the_class_s_time(app: App) -> None:
    """The random worlds: a class held for a step, during another class. The notice named "your lock"."""
    task = app.do("add", title="Reading", duration_min=45, due="2026-12-04T17:00", firmness="hard")["item"]["id"]
    held = app.do("add", title="PSYCH 1130", when="fixed", start="2026-12-01T10:00", end="2026-12-01T11:00")["item"]
    app.do("add", title="Math Disc", when="fixed", start="2026-12-01T10:00", end="2026-12-01T11:00")
    app.do("event_hold", id=held["id"], task_id=task)
    replan(app.conn, app.now_utc)
    said = notices(app)
    assert not [n for n in said if "lock" in n.lower()], said
    assert any(n.startswith("PSYCH 1130's time for Reading (Tue 10am) is during Math Disc") for n in said), said


def test_your_own_lock_is_still_your_lock(app: App) -> None:
    """A lock you made, during an event: said as yours, as before."""
    task = app.do("add", title="Reading", duration_min=45, due="2026-12-04T17:00", firmness="hard")["item"]["id"]
    app.do("add", title="Math Disc", when="fixed", start="2026-12-01T10:00", end="2026-12-01T11:00")
    app.do("pin", id=task, start="2026-12-01T10:00", end="2026-12-01T10:45", kind="locked")
    replan(app.conn, app.now_utc)
    assert any(n.startswith("Your lock on Reading (Tue 10am) is during Math Disc") for n in notices(app)), notices(app)


def test_held_and_locked_by_you_is_your_lock(app: App) -> None:
    """Locked by you as well as held: the lock is yours, said as yours."""
    task = app.do("add", title="Reading", duration_min=45, due="2026-12-04T17:00", firmness="hard")["item"]["id"]
    held = app.do("add", title="PSYCH 1130", when="fixed", start="2026-12-01T10:00", end="2026-12-01T11:00")["item"]
    app.do("add", title="Math Disc", when="fixed", start="2026-12-01T10:00", end="2026-12-01T11:00")
    app.do("event_hold", id=held["id"], task_id=task)
    app.do("pin", id=task, start="2026-12-01T10:00", end="2026-12-01T10:45", kind="locked")
    replan(app.conn, app.now_utc)
    assert any(n.startswith("Your lock on Reading") for n in notices(app)), notices(app)


def test_a_held_task_that_fits_before_what_it_waits_on_is_done_is_said_as_the_class(app: App) -> None:
    """A 30-minute step held by a class that comes before the step above it can be done: the class keeps it, and the
    plan says so in the class's name ("comes before … is done"), not "your lock"."""
    # 5 hours, as it was until 23 Dec, when what a held step waits for was due by it too and went in on the evening
    # before the class (8pm to 1am). 24 Dec, the user's answer: only a lock of yours hurries it.
    pid = app.do("add", title="Portfolio", preset="Project", due="2026-12-11T17:00", duration_min=60)["item"]["id"]
    first = app.do("add", title="Revise A", parent_id=pid, duration_min=300, due="2026-12-04T17:00", firmness="hard")
    second = app.do("add", title="Sign off", parent_id=pid, duration_min=30, due="2026-12-04T17:00", firmness="hard")
    assert first["item"]["id"] and second["item"]["id"]
    held = app.do("add", title="PSYCH 1130", when="fixed", start="2026-11-30T08:00", end="2026-11-30T08:50")["item"]
    app.do("event_choice", id=held["id"], choice="through")
    app.do("event_hold", id=held["id"], task_id=second["item"]["id"])
    replan(app.conn, app.now_utc)
    said = notices(app)
    assert not [n for n in said if "lock" in n.lower()], said
    why = "PSYCH 1130's time for Sign off (Mon 8am) comes before Revise A is done, and Sign off waits for Revise A"
    assert why in said, said


@pytest.mark.parametrize("seed", range(8))
def test_random_holds_never_say_lock_and_a_reason_names_open_work(tmp_path: Path, seed: int) -> None:
    """Random projects and to-dos, some late, a class or two held for them: no notice speaks of a lock (none was
    made), and a class's reason names a to-do still to do."""
    rng = random.Random(seed)
    app = new_app(tmp_path, now="2026-11-30T" + rng.choice(["08:00", "09:10", "13:00"]), horizon_days=7)
    pid = app.do("add", title="P", preset="Project", due="2026-12-10T17:00", duration_min=60)["item"]["id"]
    work = []
    for n in range(rng.randint(2, 4)):
        due = f"2026-{rng.choice(['11-27', '11-30', '12-02', '12-05'])}T17:00"
        made = app.do("add", title=f"Step {n}", parent_id=pid, duration_min=rng.choice([30, 60, 120, 240]), due=due,
                      firmness="hard")  # fmt: skip
        work.append(made["item"]["id"])
    events = []
    for n in range(rng.randint(1, 3)):
        start = 8 * 60 + rng.choice([0, 5, 60, 125, 300])
        day = rng.choice(["11-30", "12-01"])
        ev = app.do("add", title=f"Class {n}", when="fixed", start=f"2026-{day}T{start // 60:02d}:{start % 60:02d}",
                    end=f"2026-{day}T{(start + 55) // 60:02d}:{(start + 55) % 60:02d}")["item"]["id"]  # fmt: skip
        events.append(ev)
        if rng.random() < 0.6:
            app.do("event_choice", id=ev, choice="through")
        app.do("event_hold", id=ev, task_id=rng.choice(work))
    replan(app.conn, app.now_utc)
    said = notices(app)
    assert not [n for n in said if "lock" in n.lower()], said
    todo = {i["title"] for i in app.table("items") if i["status"] == "todo"}
    for ev in events:
        held = app.do("item", id=ev)["item"].get("holds") or {}
        if "waits" in held:
            assert held["waits"] in todo and "elsewhere" in held
