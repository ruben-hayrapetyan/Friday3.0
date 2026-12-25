"""A project's step waiting for several steps above it, and several waiting for one (28 Nov, the user: "i want to have
say one subtask waits on many things (or vice versa - many subtasks wait on one task) ... this should be possible since
we have a dependency graph"; their choice: any steps above it). One rule (core/steps.py) for the plan and the page:
these check the rule alone, the command's picks and refusals, the plan keeping every wait both ways, reorder dropping
waits that end up below (said, and undone), steps done or deleted, the "doesn't wait" switch, and random projects
where the page and the plan always agree."""

import tempfile
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from friday.core.steps import listed, waits_of
from friday.planner.service import replan
from tests.commands.helpers import App, new_app
from tests.commands.test_project_planning import blocks, minutes, project


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=14)


def shown(app: App) -> dict[int, list[int]]:
    [p] = app.do("projects")
    return {int(k): v for k, v in p["waits"].items()}


def after(found: dict[int, list[tuple[int, int]]], step: int, before: int) -> bool:
    """`step`'s first time starts once `before`'s last ends (or `step` has no time at all)."""
    return not found.get(step) or bool(found.get(before)) and found[step][0][0] >= found[before][-1][1]


# The rule alone


def test_the_rule_by_default_is_the_chain() -> None:
    assert waits_of([1, 2, 3], {}, set()) == {1: [], 2: [1], 3: [2]}


def test_the_rule_doesnt_wait_and_picks() -> None:
    assert waits_of([1, 2, 3, 4], {4: [1, 2]}, {3}) == {1: [], 2: [1], 3: [], 4: [1, 2]}


def test_the_rule_a_pick_beats_doesnt_wait_and_keeps_list_order() -> None:
    assert waits_of([5, 6, 7], {7: [6, 5]}, {7}) == {5: [], 6: [5], 7: [5, 6]}


@pytest.mark.parametrize("picked", [[3], [9], [2, 3], [2, 9]])
def test_the_rule_drops_picks_below_or_gone(picked: list[int]) -> None:
    """3 is below 2, 9 isn't a step: neither is a wait."""
    assert waits_of([1, 2, 3], {2: picked}, set())[2] == [s for s in picked if s == 1]


def test_the_rule_an_empty_pick_is_doesnt_wait_and_the_first_step_never_waits() -> None:
    assert waits_of([1, 2], {2: [], 1: [2]}, set()) == {1: [], 2: []}


def test_listed_follows_the_given_order_then_ids() -> None:
    noon, later = "2026-10-19T12:00Z", "2026-10-19T12:05Z"
    assert listed({4: later, 1: noon, 3: later, 2: later}, [3, 1]) == [3, 1, 2, 4]
    assert listed({4: noon, 1: noon, 3: later, 2: later}, [1]) == [1, 4, 2, 3]  # as they were made, not numbered


# The command


def test_one_step_waits_for_two_the_page_says_so_and_the_plan_keeps_both(app: App) -> None:
    """Read can't start before the 26th: Draft, waiting for it and Interview, comes after it. In the old chain Draft
    waited only for Interview, the step above it, and was planned days before Read."""
    made, (research, read, interview, draft) = project(
        app, "2026-10-30T17:00", [("Research", 120), ("Read", 180), ("Interview", 60), ("Draft", 240)]
    )
    app.do("edit", id=read, release="2026-10-26T09:00")
    app.do("step_any_time", id=interview, any_time=True)
    said = app.do("step_waits", id=draft, after=[read, interview])
    assert said["message"] == "Draft: after Read and Interview"
    assert shown(app) == {research: [], read: [research], interview: [], draft: [read, interview]}
    replan(app.conn, app.now_utc)
    found = blocks(app)
    assert all(found.get(s) for s in (research, read, interview, draft))
    assert after(found, draft, read) and after(found, draft, interview)


def test_two_steps_wait_for_one_and_not_for_each_other(app: App) -> None:
    """Slides can't start before the due day's morning: Essay, waiting only for Research, is planned before Slides,
    whole. Had it waited for Slides (the old chain), only four hours were left for its six."""
    made, (research, slides, essay) = project(
        app, "2026-10-29T17:00", [("Research", 120), ("Slides", 240), ("Essay", 360)]
    )
    app.do("edit", id=slides, release="2026-10-29T09:00")
    app.do("step_waits", id=essay, after=[research])
    assert shown(app) == {research: [], slides: [research], essay: [research]}
    replan(app.conn, app.now_utc)
    found = blocks(app)
    assert after(found, slides, research) and after(found, essay, research)
    assert minutes(found[essay]) == 360 and found[essay][-1][1] <= found[slides][0][0]


def test_picking_just_the_step_above_is_the_chain_as_it_was(app: App) -> None:
    made, (a, b, c) = project(app, "2026-10-30T17:00", [("A", 60), ("B", 60), ("C", 60)])
    app.do("step_any_time", id=c, any_time=True)
    app.do("step_waits", id=c, after=[b])
    assert app.do("projects")[0]["any_time"] == [] and shown(app)[c] == [b]
    stored = app.conn.execute("SELECT value FROM kv WHERE key = 'step_waits'").fetchone()
    assert stored is None or str(c) not in stored[0]


def test_picking_none_is_doesnt_wait(app: App) -> None:
    made, (a, b) = project(app, "2026-10-30T17:00", [("A", 120), ("B", 120)])
    assert app.do("step_waits", id=b, after=[])["message"] == "B doesn't wait"
    assert shown(app)[b] == []


def test_the_doesnt_wait_switch_forgets_picks(app: App) -> None:
    made, (a, b, c) = project(app, "2026-10-30T17:00", [("A", 60), ("B", 60), ("C", 60)])
    app.do("step_waits", id=c, after=[a, b])
    app.do("step_any_time", id=c, any_time=False)
    assert shown(app)[c] == [b]  # back to the chain
    app.do("step_waits", id=c, after=[a, b])
    app.do("step_any_time", id=c, any_time=True)
    assert shown(app)[c] == []


@pytest.mark.parametrize("which", ["itself", "below", "another project's", "not a step"])
def test_what_a_step_cant_wait_for(app: App, which: str) -> None:
    made, (a, b, c) = project(app, "2026-10-30T17:00", [("A", 60), ("B", 60), ("C", 60)])
    _, (other,) = project(app, "2026-10-30T17:00", [("Elsewhere", 60)], title="Other")
    loose = app.do("add", title="Laundry", duration_min=30)["item"]["id"]
    target, words = {"itself": (b, "itself"), "below": (c, "below"), "another project's": (other, "isn't a step"),
                     "not a step": (loose, "isn't a step")}[which]  # fmt: skip
    with pytest.raises(Exception, match=words):
        app.do("step_waits", id=b, after=[a, target])
    assert shown_of(app, made)[b] == [a]  # nothing changed


def shown_of(app: App, project_id: int) -> dict[int, list[int]]:
    p = next(p for p in app.do("projects") if p["item"]["id"] == project_id)
    return {int(k): v for k, v in p["waits"].items()}


def test_only_a_projects_step_picks_what_it_waits_for(app: App) -> None:
    loose = app.do("add", title="Laundry", duration_min=30)["item"]["id"]
    with pytest.raises(Exception, match="only a project's step"):
        app.do("step_waits", id=loose, after=[])


def test_undo_gives_back_what_it_waited_for(app: App) -> None:
    made, (a, b, c) = project(app, "2026-10-30T17:00", [("A", 60), ("B", 60), ("C", 60)])
    app.do("step_waits", id=c, after=[a, b])
    app.do("undo", command_id=app.results[-1].command_id)
    assert shown(app)[c] == [b]


# Reorder


def test_moving_a_step_above_what_it_waits_for_drops_that_wait_and_says_so(app: App) -> None:
    made, (a, b, c, d) = project(app, "2026-10-30T17:00", [("A", 60), ("B", 60), ("C", 60), ("D", 60)])
    app.do("step_waits", id=d, after=[a, c])
    said = app.do("reorder", parent_id=made, ids=[a, d, b, c])
    moved = app.results[-1].command_id
    assert "D no longer waits for C" in said["message"] and "D no longer waits for A" not in said["message"]
    assert shown(app)[d] == [a]
    app.do("undo", command_id=moved)
    assert shown(app)[d] == [a, c]  # Undo gives back the order and the wait


def test_moving_what_a_step_waits_for_below_it_drops_that_wait(app: App) -> None:
    made, (a, b, c) = project(app, "2026-10-30T17:00", [("A", 60), ("B", 60), ("C", 60)])
    app.do("step_waits", id=c, after=[a, b])
    said = app.do("reorder", parent_id=made, ids=[b, c, a])
    assert "C no longer waits for A" in said["message"]
    assert shown(app)[c] == [b]


def test_a_reorder_that_drops_nothing_says_only_reordered(app: App) -> None:
    made, (a, b, c) = project(app, "2026-10-30T17:00", [("A", 60), ("B", 60), ("C", 60)])
    app.do("step_waits", id=c, after=[a])
    assert app.do("reorder", parent_id=made, ids=[b, a, c])["message"] == "Reordered"
    assert shown(app)[c] == [a]


# Done and deleted


def test_a_step_waiting_for_a_done_one_and_an_open_one_waits_only_for_the_open_one(app: App) -> None:
    made, (a, b, c) = project(app, "2026-10-30T17:00", [("A", 120), ("B", 120), ("C", 120)])
    app.do("step_any_time", id=b, any_time=True)
    app.do("step_waits", id=c, after=[a, b])
    app.do("done", id=a)
    replan(app.conn, app.now_utc)
    found = blocks(app)
    assert after(found, c, b) and found.get(c)
    assert shown(app)[c] == [a, b]  # the page still says what you picked; A is ticked off


def test_a_deleted_step_is_no_wait(app: App) -> None:
    made, (a, b, c) = project(app, "2026-10-30T17:00", [("A", 60), ("B", 60), ("C", 60)])
    app.do("step_waits", id=c, after=[a, b])
    app.do("drop", id=a)
    assert shown(app)[c] == [b]
    replan(app.conn, app.now_utc)
    assert after(blocks(app), c, b)


# Random projects: the page and the plan agree, and no step is planned before anything it waits for


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(data=st.data(), count=st.integers(2, 6))
def test_random_projects_the_page_and_the_plan_agree(data: st.DataObject, count: int) -> None:
    app = new_app(Path(tempfile.mkdtemp()), horizon_days=14)
    lengths = data.draw(st.lists(st.sampled_from([30, 60, 90, 120]), min_size=count, max_size=count))
    made, ids = project(app, "2026-10-30T17:00", [(f"S{n}", m) for n, m in enumerate(lengths)])
    order = data.draw(st.permutations(ids))
    app.do("reorder", parent_id=made, ids=list(order))
    for n, step in enumerate(order):
        how = data.draw(st.sampled_from(["chain", "alone", "pick"]))
        if how == "alone":
            app.do("step_any_time", id=step, any_time=True)
        elif how == "pick" and n:
            picked = data.draw(st.lists(st.sampled_from(order[:n]), unique=True))
            app.do("step_waits", id=step, after=picked)
    if data.draw(st.booleans()):  # a later reorder: picks now below drop
        app.do("reorder", parent_id=made, ids=list(data.draw(st.permutations(ids))))
    page = shown(app)
    [p] = app.do("projects")
    now = [c["id"] for c in p["children"]]
    assert page == waits_of(now, {s: page[s] for s in page}, set())  # every wait is above its step
    replan(app.conn, app.now_utc)
    found = blocks(app)
    for step, before in page.items():
        for b in before:
            assert after(found, step, b), (step, b, page)
