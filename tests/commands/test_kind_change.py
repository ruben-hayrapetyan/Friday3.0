"""A to-do's kind changed brings that kind's settings with it, keeping what you set yourself (1 Dec, the user: "why is
my projects in my errands?", then "Yes, but keep my own edits"). Before, picking a kind in To-do details, the Inbox or
Bulk changed only its name: the Psych Final Portfolio's steps, guessed as Errands, made Assignments were still one
sitting of "physical" work, and a coding project made a Side project still a one-hour sitting.

The rule, said once: a setting still at the old kind's value takes the new kind's; one that differs (yours, or set by
something else Friday knows, like a due's deadline) stays, and a length you typed always stays."""

import random
from pathlib import Path
from typing import Any

import pytest

from friday.core.presets import DEFAULT_PRESETS
from tests.commands.helpers import App, new_app

DUE = "2026-03-20T17:00"
# a Goal needs a window of its own (a release and a due) to be added at all
TODO_KINDS = sorted(k for k, p in DEFAULT_PRESETS.items() if p.when != "fixed" and p.amount != "target")


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def row(app: App, item_id: int) -> dict[str, Any]:
    return next(r for r in app.table("items") if r["id"] == item_id)


def add(app: App, text: str, **fields: Any) -> int:
    return app.do("add", text=text, **fields)["item"]["id"]


# --- the reported cases ---------------------------------------------------------------------------------------------


def test_a_guessed_errand_step_made_an_assignment_is_done_in_pieces_as_deep_work(app: App) -> None:
    project = add(app, "Psych Final Portfolio", preset="Project", due=DUE)
    step = add(app, "What did you do and how was it helpful", preset="Errand", parent_id=project, duration_min=300)
    assert (row(app, step)["shape"], row(app, step)["energy"]) == ("one_sitting", "physical")
    app.do("edit", id=step, preset="Assignment")
    got = row(app, step)
    assert got["preset"] == "Assignment"
    assert (got["shape"], got["energy"], got["min_chunk_units"], got["chunk_cost"]) == ("split", "deep", 2, 0.1)
    assert got["duration_units"] == 20, "the 5 hours you typed stay"
    assert got["firmness"] == "none", "no due of its own: no deadline, as an Assignment added without one"


def test_an_errand_made_a_side_project_is_open_ended_spare_time_work(app: App) -> None:
    made = add(app, "Make Chess Zero", preset="Errand")
    app.do("edit", id=made, preset="Side project")
    got = row(app, made)
    assert (got["when_kind"], got["amount"], got["duration_units"]) == ("anytime", "open", None)
    assert (got["daily_ceiling_units"], got["shape"], got["min_chunk_units"], got["energy"]) == (4, "split", 3, "deep")


def test_an_errand_with_a_due_made_a_side_project_keeps_its_due_and_takes_the_rest(app: App) -> None:
    made = add(app, "Kalshi engine demo", preset="Errand", due=DUE)
    app.do("edit", id=made, preset="Side project")
    got = row(app, made)
    assert (got["preset"], got["amount"], got["when_kind"]) == ("Side project", "fixed", "window")
    assert got["due_utc"] is not None
    assert (got["shape"], got["energy"], got["firmness"]) == ("split", "deep", "hard"), "a due stays a deadline"


def test_one_sitting_you_chose_keeps_a_to_do_out_of_open_ended_work(app: App) -> None:
    made = add(app, "Mock interview", preset="Assignment")
    app.do("edit", id=made, shape="one_sitting")
    app.do("edit", id=made, preset="Side project")
    got = row(app, made)
    assert (got["preset"], got["shape"], got["amount"]) == ("Side project", "one_sitting", "fixed")
    assert got["min_chunk_units"] == 3 and got["firmness"] == "none", "the rest is a Side project's"


def test_the_item_query_says_what_the_new_kind_does(app: App) -> None:
    made = add(app, "Kalshi mispricing and arbitrage engine", preset="Errand")
    item = app.do("edit", id=made, preset="Side project")["item"]
    assert (item["preset"], item["amount"], item["when"], item["shape"]) == ("Side project", "open", "anytime", "split")


# --- what you set yourself stays ------------------------------------------------------------------------------------


def test_a_length_you_typed_stays_even_when_it_is_the_old_kinds_length(app: App) -> None:
    made = add(app, "Revise intro", preset="Errand", duration_min=60)  # exactly an Errand's hour, but yours
    app.do("edit", id=made, preset="Assignment")
    assert row(app, made)["duration_units"] == 4


def test_a_kinds_length_you_never_changed_becomes_the_new_kinds(app: App) -> None:
    made = add(app, "Problem set", preset="Errand")
    assert row(app, made)["duration_source"] != "you"
    app.do("edit", id=made, preset="Assignment")
    assert row(app, made)["duration_units"] == DEFAULT_PRESETS["Assignment"].duration_units


def test_a_setting_you_changed_stays(app: App) -> None:
    made = add(app, "Read chapter 4", preset="Assignment")
    app.do("edit", id=made, energy="light")
    app.do("edit", id=made, preset="Errand")
    got = row(app, made)
    assert got["energy"] == "light"
    assert got["shape"] == "one_sitting", "the rest still the old kind's: the new kind's"


def test_settings_given_with_the_kind_win(app: App) -> None:
    made = add(app, "Lab report", preset="Errand")
    app.do("edit", id=made, preset="Assignment", shape="one_sitting", energy="light")
    got = row(app, made)
    assert (got["preset"], got["shape"], got["energy"]) == ("Assignment", "one_sitting", "light")
    assert got["min_chunk_units"] == 2


def test_the_same_kind_picked_again_changes_nothing(app: App) -> None:
    made = add(app, "Essay", preset="Assignment")
    app.do("edit", id=made, energy="light", shape="one_sitting")
    before = row(app, made)
    app.do("edit", id=made, preset="Assignment")
    after = row(app, made)
    assert {k: v for k, v in after.items() if k != "updated_utc"} == {
        k: v for k, v in before.items() if k != "updated_utc"
    }


# --- deadlines, events, undo ----------------------------------------------------------------------------------------


def test_a_due_stays_a_deadline_whatever_the_kind(app: App) -> None:
    made = add(app, "Send the form", preset="Assignment", due=DUE)
    assert row(app, made)["firmness"] == "hard"
    app.do("edit", id=made, preset="Errand")
    assert row(app, made)["firmness"] == "hard", "a due you gave is a deadline, on any kind"


def test_a_softness_you_chose_on_a_due_stays(app: App) -> None:
    made = add(app, "Problem set 5", preset="Assignment", due=DUE)
    app.do("edit", id=made, firmness="soft")  # yours: soft (no kind here is soft with a due but Reading)
    app.do("edit", id=made, preset="Errand")
    assert row(app, made)["firmness"] == "soft", "you chose soft: it stays"


def test_maybe_is_tentative_and_back_again_is_planned(app: App) -> None:
    made = add(app, "Try the climbing gym", preset="Errand")
    app.do("edit", id=made, preset="Maybe")
    assert row(app, made)["certainty"] == "tentative"
    app.do("edit", id=made, preset="Errand")
    assert row(app, made)["certainty"] == "planned"


def test_a_to_do_given_an_event_kind_stays_a_to_do(app: App) -> None:
    made = add(app, "Office hours prep", preset="Errand")
    app.do("edit", id=made, preset="Class")
    got = row(app, made)
    assert got["when_kind"] == "window" and got["start_utc"] is None
    assert (got["shape"], got["energy"]) == ("one_sitting", "physical"), "an event kind has no to-do settings to bring"


def test_an_event_given_another_event_kind_keeps_its_time(app: App) -> None:
    event = app.do("add", title="LING 1100", when="fixed", start="2026-03-17T09:05", end="2026-03-17T09:55")
    made = event["item"]["id"]
    app.do("edit", id=made, preset="Class")
    got = row(app, made)
    assert (got["when_kind"], got["event_kind"], got["start_utc"] is not None) == ("fixed", "class", True)


def test_one_undo_puts_every_setting_back(app: App) -> None:
    made = add(app, "Make Shellshock io RL algorithm", preset="Errand")
    before = row(app, made)
    app.do("edit", id=made, preset="Side project")
    app.do("undo", command_id=app.results[-1].command_id)
    after = row(app, made)
    assert {k: v for k, v in after.items() if k != "updated_utc"} == {
        k: v for k, v in before.items() if k != "updated_utc"
    }


def test_a_step_made_longer_by_its_new_kind_updates_its_projects_rest(app: App) -> None:
    project = add(app, "Portfolio", preset="Project", due=DUE)
    step = add(app, "Outline", preset="Errand", parent_id=project)
    app.do("edit", id=step, preset="Assignment")
    steps = [c for c in app.do("projects")[0]["children"] if c["id"] == step]
    assert steps and steps[0]["duration_min"] == 120


# --- every pair of kinds, with random edits of yours -----------------------------------------------------------------

SETTINGS = {
    "shape": ["split", "one_sitting"],
    "energy": ["deep", "light", "physical"],
    "importance": [1, 2, 4, 5],
}


@pytest.mark.parametrize("seed", range(12))
def test_random_kind_changes_keep_yours_and_bring_the_rest(tmp_path: Path, seed: int) -> None:
    rnd = random.Random(seed)
    app = new_app(tmp_path)
    for n in range(10):
        old, new = rnd.sample(TODO_KINDS, 2)
        dated = rnd.random() < 0.4 and "Side project" not in (old, new)  # an open-ended to-do has no due
        made = add(app, f"Thing {n}", preset=old, **({"due": DUE} if dated else {}))
        fresh = add(app, f"Fresh {n}", preset=new, **({"due": DUE} if dated else {}))
        mine = {}
        for f, vals in SETTINGS.items():
            left = [v for v in vals if v not in (row(app, made)[f], row(app, fresh)[f])]
            if "Side project" in (old, new) and f == "shape":
                continue  # open-ended work can't be one sitting: a test of its own below
            if left and rnd.random() < 0.5:
                mine[f] = rnd.choice(left)
        if mine:
            app.do("edit", id=made, **mine)
        app.do("edit", id=made, preset=new)
        got, like = row(app, made), row(app, fresh)
        for f in ("when_kind", "amount", "shape", "energy", "importance", "certainty", "chunk_cost", "firmness"):
            want = mine.get(f, like[f])
            assert got[f] == want, (seed, n, old, new, f, got[f], want)
        # and back: the old kind's settings again, yours still yours
        app.do("edit", id=made, preset=old)
        back = row(app, made)
        for f, v in mine.items():
            assert back[f] == v, (seed, n, old, new, f)
