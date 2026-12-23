"""The crowd of simulated people (tests/stress/crowd.py; the big runs are on debian, TESTING.md). 23 Dec, the user, on
the proposed changes: "do the ohter suggestions in order", the first of them people living in Friday before a release.

Held here: a crash is never taken for a refusal, every command is in some life or left out with a reason, nothing calls
outside, a story plays the same twice, a fault is cut down to the few steps that cause it, and every story kept in
tests/stress/stories (each a fault once found, now fixed) is lived without one."""

import json
import socket
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from friday.commands.registry import REGISTRY
from friday.core.items import FieldError
from tests.stress import crowd, harness
from tests.stress.steps import LEFT_OUT, made_up

STORIES = sorted((Path(__file__).parent / "stress" / "stories").glob("*.json"))
TIMED_PAST = [  # 20 Dec, a client's Friday: a side project timed past its hour stopped every new plan that day
    {"do": "add", "input": {"title": "Novel", "preset": "Side project"}},
    {"do": "add", "input": {"title": "Essay", "duration_min": 120, "due": "2026-10-21T17:00"}},
    {"do": "start", "input": {"id": {"made": [0, "items", 0]}}},
    {"pass": 90},
    {"do": "stop", "input": {"id": {"made": [0, "items", 0]}}},
    {"plan": []},
]


@pytest.fixture
def broken(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Friday with a planted fault: finishing something called Trap breaks in the database, as undo of a new category
    did (22 Dec)."""
    done = REGISTRY["done"].fn

    def trapped(ctx: Any, inp: Any) -> Any:
        if ctx.conn.execute("SELECT 1 FROM items WHERE id = ? AND title = 'Trap'", [inp.id]).fetchone():
            raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")
        return done(ctx, inp)

    monkeypatch.setitem(REGISTRY, "done", crowd.replace(REGISTRY["done"], fn=trapped))


def test_a_crash_is_not_a_refusal(broken: None) -> None:
    with harness.isolated() as folder:
        world = harness.World.fresh(folder, "one", "2026-10-19T09:00")
        assert isinstance(world.try_do("done", id=999), FieldError), "a refusal is an answer"
        trap = world.do("add", title="Trap")["item"]["id"]
        with pytest.raises(sqlite3.IntegrityError):
            world.try_do("done", id=trap)


def test_nothing_calls_outside_and_a_try_is_a_fault() -> None:
    with harness.isolated() as folder:
        life = crowd.Life(folder)
        with pytest.raises(OSError, match="stays on this computer"):
            socket.create_connection(("friday-scheduler.com", 443), timeout=1)
        assert [f.rule for f in life.outside()] == ["outside"]


def test_every_command_is_in_some_life_or_left_out_with_a_reason() -> None:
    assert not set(LEFT_OUT) - set(REGISTRY), "left out, but not a command any more"
    assert all(len(why) > 10 for why in LEFT_OUT.values())
    changing = {n for n, spec in REGISTRY.items() if spec.affects_plan} - set(LEFT_OUT)
    assert not {n for n in changing if not made_up(n)}, "these change the plan and no life uses them"


def test_a_story_plays_the_same_twice() -> None:
    person = crowd.person_of(3)
    first, second = crowd.live(person, 25), crowd.live(person, 25)
    assert first.steps == second.steps
    assert [f.signature for f in first.faults] == [f.signature for f in second.faults]


def test_a_fault_is_cut_down_to_the_steps_that_cause_it(broken: None) -> None:
    noise = [{"do": "add", "input": {"title": f"Task {n}", "duration_min": 30}} for n in range(8)]
    story = [*noise[:5], {"do": "add", "input": {"title": "Trap"}}, *noise[5:], {"pass": 60}, {"plan": []},
             {"do": "done", "input": {"id": {"made": [2, "items", 0]}}},
             {"do": "done", "input": {"id": {"made": [5, "items", 0]}}}, {"pass": 30}]  # fmt: skip
    (fault,) = crowd.play(story).faults
    assert fault.rule == "crash" and "IntegrityError" in fault.what
    assert crowd.cut(story, fault) == [
        {"do": "add", "input": {"title": "Trap"}},
        {"do": "done", "input": {"id": {"made": [0, "items", 0]}}},
    ]


def test_a_change_made_while_friday_plans_is_kept() -> None:
    story = [
        {"do": "add", "input": {"title": "Essay", "duration_min": 60}},
        {"plan": [{"do": "add", "input": {"title": "Quiz", "duration_min": 30}}]},
    ]
    lived = crowd.play(story)
    assert not lived.faults, lived.faults
    assert lived.titles >= {"Essay", "Quiz"}


def test_a_side_project_timed_past_its_hour_still_gets_a_plan() -> None:
    assert not crowd.play(TIMED_PAST).faults


@pytest.mark.parametrize("path", STORIES, ids=[p.stem for p in STORIES])
def test_a_story_once_broken_is_lived_without_a_fault(path: Path) -> None:
    told = json.loads(path.read_text())
    assert not crowd.play(told["steps"], told.get("start", crowd.START)).faults


@pytest.mark.parametrize("n", range(4))
def test_a_few_people_live_without_a_fault(n: int) -> None:
    lived = crowd.live(crowd.person_of(n), 40)
    assert not lived.faults, "\n".join(f"{f.rule} at step {f.step}: {f.what}" for f in lived.faults)
