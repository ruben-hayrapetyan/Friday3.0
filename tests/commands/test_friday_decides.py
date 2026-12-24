""" "Friday decides" on a to-do's length (22 Dec, the user: "the 'friday decides' button doesn't actually do anything
... even when it is predicting, its usually not correct"; UI/friday-decides, approved). No length sent, or none on
purpose (null), is Friday's to decide, when it's added and when it's edited; the length you see is the one planned."""

import random
from pathlib import Path
from typing import Any

import pytest

from friday.commands.items import guessed_minutes
from friday.commands.registry import Ctx
from friday.commands.writer import Writer
from friday.core.items import FieldError
from friday.planner.snapshot import take_snapshot
from friday.planner.store import kv_set, load_settings
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, now="2026-10-01T09:00")
    app.do("area_add", name="CHEM 2090")
    return app


def finish(app: App, title: str, minutes: int, preset: str = "Assignment", **more: Any) -> int:
    """One finished and timed, a day on from the last."""
    made = app.do("add", title=title, preset=preset, duration_min=60, **more)["item"]["id"]
    app.now_utc += 1440
    app.do("done", id=made, actual_min=minutes)
    return made


def item(app: App, id: int) -> dict[str, Any]:
    return app.do("item", id=id)["item"]


SETS = 195  # what one takes after `problem_sets`: most of the way from an Assignment's usual 2h to their 200 minutes


def problem_sets(app: App, *minutes: int) -> None:
    for n, m in enumerate(minutes or (180, 200, 220)):
        finish(app, f"Chem problem set {n + 1}", m)


# ---- adding ----


def test_left_alone_or_pressed_its_the_same_length(app: App) -> None:
    problem_sets(app)
    untouched = app.do("add", title="Chem problem set 8", preset="Assignment")["item"]
    pressed = app.do("add", title="Chem problem set 9", preset="Assignment", duration_min=None)["item"]
    assert pressed["duration_min"] == untouched["duration_min"] == SETS
    assert pressed["length_by"] == untouched["length_by"] == "friday"


def test_pressed_with_nothing_timed_it_has_its_kinds_length_and_is_planned(app: App) -> None:
    """It was made with no length at all, and never planned."""
    made = app.do("add", title="Chem problem set 1", preset="Assignment", duration_min=None)["item"]
    assert (made["duration_min"], made["remaining_min"], made["length_by"]) == (120, 120, "friday")
    low, high = made["estimate"].pop("range")
    assert made["estimate"] == {"method": "usual", "like": 0} and low < 120 < high


def test_pressed_after_typing_a_length_friday_decides(app: App) -> None:
    made = app.do("add", text="chem problem set ~4h /assignment", duration_min=None)["item"]
    assert (made["duration_min"], made["length_by"]) == (120, "friday")


def test_pressed_on_a_repeat_its_kinds_length(app: App) -> None:
    app.do("add", title="Chem problem set", preset="Assignment", every="week", duration_min=None)
    assert {r["duration_units"] for r in app.table("items")} == {8}


def test_a_hard_deadline_is_no_longer(app: App) -> None:
    """It was the cautious end of the range, 4 in 5 finished sooner, shown as the guess: "about 4h" for nearly all."""
    problem_sets(app)
    due = app.do("add", title="Chem problem set 8", preset="Assignment", due="2026-10-20T17:00")["item"]
    loose = app.do("add", title="Chem problem set 9", preset="Assignment")["item"]
    assert (due["firmness"], loose["firmness"]) == ("hard", "none")
    assert due["duration_min"] == loose["duration_min"]


# ---- a to-do's details ----


def test_pressed_on_a_length_of_yours_it_becomes_fridays(app: App) -> None:
    problem_sets(app)
    mine = app.do("add", title="Chem problem set 8", preset="Assignment", duration_min=60)["item"]
    assert mine["length_by"] == "you"
    now = app.do("edit", id=mine["id"], duration_min=None)["item"]
    assert (now["duration_min"], now["remaining_min"], now["length_by"]) == (SETS, SETS, "friday")
    assert now["estimate"]["like"] == 3 and now["estimate"]["range_min"] == [180, 220]
    stored = next(r for r in app.table("items") if r["id"] == mine["id"])
    assert (stored["duration_source"], stored["your_estimate_units"]) == ("estimate", None)


def test_undo_brings_your_length_back(app: App) -> None:
    mine = app.do("add", title="Chem problem set 8", preset="Assignment", duration_min=45)["item"]["id"]
    pressed = app.full("edit", payload={"id": mine, "duration_min": None}, provisional=False)
    app.do("undo", command_id=pressed.command_id)
    assert (item(app, mine)["duration_min"], item(app, mine)["length_by"]) == (45, "you")


def test_a_length_you_give_after_is_yours_again(app: App) -> None:
    made = app.do("add", title="Chem problem set 8", preset="Assignment")["item"]["id"]
    now = app.do("edit", id=made, duration_min=75)["item"]
    assert (now["duration_min"], now["length_by"]) == (75, "you")


def test_pressing_gives_exactly_what_the_details_said_it_would(app: App) -> None:
    problem_sets(app, 90, 240, 400)
    mine = app.do("add", title="Chem problem set 8", preset="Assignment", duration_min=60)["item"]["id"]
    said = app.do("item", id=mine)["guess"]
    now = app.do("edit", id=mine, duration_min=None)["item"]
    assert (now["duration_min"], now["estimate"]) == (said["minutes"], said["detail"])


@pytest.mark.parametrize("seed", range(6))
def test_whatever_you_timed_the_details_and_the_button_agree(tmp_path: Path, seed: int) -> None:
    app, rng = new_app(tmp_path, now="2026-10-01T09:00"), random.Random(seed)
    names = ["Chem problem set", "Math homework", "Email the dean", "Chem lab report"]
    for n in range(rng.randint(0, 10)):
        finish(app, f"{rng.choice(names)} {n}", rng.randint(1, 500), rng.choice(["Assignment", "Reading"]))
    for n, name in enumerate(names):
        mine = app.do("add", title=f"{name} {90 + n}", preset="Assignment", duration_min=60)["item"]["id"]
        said = app.do("item", id=mine)["guess"]["minutes"]
        now = app.do("edit", id=mine, duration_min=None)["item"]
        fresh = app.do("add", title=f"{name} {80 + n}", preset="Assignment")["item"]
        assert now["duration_min"] == said == fresh["duration_min"] == now["remaining_min"] > 0


def test_an_event_has_no_guess_and_keeps_its_times(app: App) -> None:
    made = app.do("add", title="Dentist", start="2026-10-05T10:00", end="2026-10-05T11:00")["item"]
    assert app.do("item", id=made["id"])["guess"] is None and made["length_by"] is None
    app.do("edit", id=made["id"], duration_min=None)
    assert (item(app, made["id"])["start"], item(app, made["id"])["end"]) == ("2026-10-05T10:00", "2026-10-05T11:00")


def test_one_time_of_a_repeat_takes_the_guess_alone(app: App) -> None:
    app.do("add", title="Chem problem set", preset="Assignment", every="week", duration_min=45)
    first, second = [r["id"] for r in app.table("items")][:2]
    now = app.do("edit", id=first, duration_min=None)["item"]
    assert (now["duration_min"], item(app, second)["duration_min"]) == (120, 45)


def test_every_time_of_a_repeat_from_a_date(app: App) -> None:
    app.do("add", title="Chem problem set", preset="Assignment", every="week", duration_min=45)
    first = app.table("items")[0]
    app.do("edit", id=first["id"], duration_min=None, from_date=first["occurrence_date"])
    assert {r["duration_units"] for r in app.table("items") if r["status"] == "todo"} == {8}


# ---- a repeating to-do's length (22 Dec, the review: one you typed was called Friday's guess, and one left to
# Friday was its kind's usual length whatever you'd timed) ----


def times(app: App, **having: Any) -> list[dict[str, Any]]:
    """Each open time of the repeats, as its details say it."""
    found = [r for r in app.table("items") if r["series_id"] and r["status"] == "todo"]
    return [item(app, r["id"]) for r in found if all(r[k] == v for k, v in having.items())]


def lengths(app: App) -> set[tuple[int, str]]:
    return {(t["duration_min"], t["length_by"]) for t in times(app)}


@pytest.mark.parametrize("how", ["add", "text", "series_add", "repeat"])
def test_the_length_you_type_for_a_repeat_is_yours(app: App, how: str) -> None:
    problem_sets(app)
    if how == "add":
        app.do("add", title="Chem problem set", preset="Assignment", every="week", duration_min=45)
    elif how == "text":
        app.do("add", text="chem problem set 45m every week /assignment")
    elif how == "series_add":
        app.do("series_add", title="Chem problem set", preset="Assignment", every="week", duration_min=45)
    else:
        made = app.do("add", title="Chem problem set", preset="Assignment", duration_min=45, due="2026-10-05T17:00")
        app.do("repeat", id=made["item"]["id"], every="week")
    assert len(times(app)) > 1 and lengths(app) == {(45, "you")}


@pytest.mark.parametrize("how", ["add", "text", "series_add"])
def test_a_repeat_left_to_friday_is_what_you_timed(app: App, how: str) -> None:
    problem_sets(app)
    if how == "text":
        app.do("add", text="chem problem set every week /assignment")
    else:
        app.do(how, title="Chem problem set", preset="Assignment", every="week")
    assert len(times(app)) > 1 and lengths(app) == {(SETS, "friday")}
    assert times(app)[0]["estimate"]["like"] == 3, "and says what it's from"


def test_its_later_times_follow_what_youve_timed_since(app: App) -> None:
    made = app.do("add", title="Chem problem set", preset="Assignment", every="week")
    assert lengths(app) == {(120, "friday")}
    problem_sets(app)
    before = {t["id"] for t in times(app)}
    app.now_utc += 14 * 1440
    app.do("materialize")
    new = [t for t in times(app, series_id=made["series_id"]) if t["id"] not in before]
    assert new and {(t["duration_min"], t["length_by"]) for t in new} == {(SETS, "friday")}


def test_its_later_times_keep_a_length_of_yours(app: App) -> None:
    app.do("add", title="Chem problem set", preset="Assignment", every="week", duration_min=45)
    problem_sets(app)
    app.now_utc += 14 * 1440
    app.do("materialize")
    assert lengths(app) == {(45, "you")}


@pytest.mark.parametrize("how", ["edit", "series_edit"])
def test_every_time_of_a_repeat_given_a_length_is_yours_and_given_back_is_fridays(app: App, how: str) -> None:
    problem_sets(app)
    series = app.do("add", title="Chem problem set", preset="Assignment", every="week")["series_id"]
    first = times(app)[0]

    def change(minutes: int | None) -> None:
        nonlocal series
        if how == "edit":
            at = next(r for r in app.table("items") if r["id"] == first["id"])["occurrence_date"]
            app.do("edit", id=first["id"], duration_min=minutes, from_date=at)
        else:
            series = app.do("series_edit", id=series, duration_min=minutes)["id"]

    change(75)
    assert lengths(app) == {(75, "you")}
    change(None)
    assert lengths(app) == {(SETS, "friday")}
    app.now_utc += 14 * 1440
    app.do("materialize")
    assert lengths(app) == {(SETS, "friday")}, "and so are those made later"


def test_a_repeat_from_before_says_whose_its_length_is(app: App) -> None:
    """Made before 22 Dec, a repeat kept nothing of whose its length was: one that isn't its kind's was typed."""
    app.do("add", title="Chem problem set", preset="Assignment", every="week", duration_min=45)
    app.do("add", title="Reading for class", preset="Reading", every="week")
    app.conn.execute(
        "UPDATE items SET duration_source = NULL, your_estimate_units = NULL, friday_estimate_units = NULL"
    )
    app.conn.execute(
        "UPDATE series SET template = json_remove(template, '$.duration_source', '$.your_estimate_units', "
        "'$.friday_estimate_units', '$.estimate_detail')"
    )
    assert {(t["title"], t["length_by"]) for t in times(app)} == {
        ("Chem problem set", "you"), ("Reading for class", "friday")}  # fmt: skip
    problem_sets(app)
    app.now_utc += 14 * 1440
    app.do("materialize")
    assert {t["duration_min"] for t in times(app) if t["title"] == "Chem problem set"} == {45}


# ---- it stays Friday's to decide ----


def test_another_title_kind_or_tag_is_decided_again(app: App) -> None:
    problem_sets(app)
    for n in range(3):
        finish(app, f"Chapter {n}", 30, "Reading")
    made = app.do("add", title="Email the dean", preset="Assignment")["item"]
    assert 120 < made["duration_min"] < SETS  # nothing like it: some of the way to what your Assignments take
    now = app.do("edit", id=made["id"], title="Chapter 9", preset="Reading")["item"]
    assert now["duration_min"] <= 45 and now["length_by"] == "friday"  # toward the half hour yours take


def test_a_new_number_or_a_note_changes_nothing(app: App) -> None:
    problem_sets(app)
    made = app.do("add", title="Chem problem set 8", preset="Assignment")["item"]
    for n in (5, 6, 7):
        finish(app, f"Chem problem set {n}", 900)
    assert (
        app.do("add", title="Chem problem set 9", preset="Assignment")["item"]["duration_min"] > 210
    )  # it says more now
    for change in ({"title": "chem Problem Set 11"}, {"notes": "ask in section"}, {"due": "2026-10-20T17:00"}):
        assert app.do("edit", id=made["id"], **change)["item"]["duration_min"] == made["duration_min"]


@pytest.mark.parametrize("said", [{"title": "Chem problem set 8, problems 1-20"}, {"notes": "Do problems 1-20."}])
def test_a_size_said_later_is_read(app: App, said: dict[str, str]) -> None:
    """24 Dec, change 7: "problems 1-20", in its title or its notes, is five hours of them; the note's gone, so is
    that."""
    made = app.do("add", title="Chem problem set 8", preset="Assignment")["item"]
    now = app.do("edit", id=made["id"], **said)["item"]
    assert (made["duration_min"], now["duration_min"], now["length_by"]) == (120, 300, "friday")
    assert now["estimate"]["size"] == {"problems": 20}
    back = app.do("edit", id=made["id"], title="Chem problem set 8", notes="")["item"]
    assert back["duration_min"] == 120


def test_the_size_of_what_you_finished_counts_too(app: App) -> None:
    for n in range(1, 5):
        finish(app, f"Chem problem set {n}, problems 1-5", 75)
    short, long = (app.do("add", title=f"Chem problem set 8, problems 1-{n}")["item"]["duration_min"] for n in (5, 20))
    assert short <= 90 and long >= 240


def test_a_length_of_yours_stays_whatever_else_changes(app: App) -> None:
    problem_sets(app)
    mine = app.do("add", title="Email the dean", preset="Assignment", duration_min=15)["item"]["id"]
    now = app.do("edit", id=mine, title="Chem problem set 8", preset="Reading")["item"]
    assert (now["duration_min"], now["length_by"]) == (15, "you")


# ---- what it learns from ----


def test_none_of_it_says_nothing_about_how_long_it_takes(app: App) -> None:
    problem_sets(app)
    app.conn.execute("UPDATE completions SET actual_minutes = 0 WHERE id = 1")  # "None of it", answered in the Inbox
    made = app.do("add", title="Chem problem set 8", preset="Assignment")["item"]
    assert made["estimate"]["range_min"] == [200, 220]
    assert app.do("learning")["progress"]["lengths"]["have"] == 2


def test_switched_off_its_the_kinds_length(app: App) -> None:
    problem_sets(app)
    assert app.do("learning")["durations"] == {"in_use": True, "n": 3}  # on from the start
    app.do("learn_module", module="durations", use=False)
    made = app.do("add", title="Chem problem set 8", preset="Assignment")["item"]
    assert (made["duration_min"], made["estimate"]["method"]) == (120, "usual")
    app.do("learn_module", module="durations", use=True)
    assert app.do("add", title="Chem problem set 9", preset="Assignment")["item"]["duration_min"] == SETS


def test_start_over_forgets_what_you_timed_before(app: App) -> None:
    problem_sets(app)
    app.now_utc += 60
    app.do("learn_reset", module="durations")
    assert app.do("add", title="Chem problem set 8", preset="Assignment")["item"]["estimate"]["method"] == "usual"


# ---- the length you see is the length that's planned ----


def test_an_assignment_is_planned_at_the_length_it_shows(app: App) -> None:
    """Since 2 Nov Assignments could be planned at 75% of their length with nothing on the screen saying so; a share
    accepted then changes nothing now."""
    kv_set(app.conn, "length_shares", {"Assignment": 0.75})
    mine = app.do("add", title="Chem problem set 8", preset="Assignment", duration_min=120)["item"]["id"]
    planned = next(i for i in take_snapshot(app.conn, app.now_utc).items if i.id == mine)
    assert planned.duration_units == 8


def test_the_inboxs_guess_is_the_one_you_get(app: App) -> None:
    problem_sets(app)
    ctx = Ctx(app.conn, Writer(app.conn, 1), app.now_utc, "you", 1, load_settings(app.conn))
    shown = guessed_minutes(ctx, {"title": "Chem problem set 8", "preset": "Assignment"})
    assert shown == app.do("add", title="Chem problem set 9", preset="Assignment")["item"]["duration_min"] == SETS


def test_a_length_of_nothing_is_still_refused(app: App) -> None:
    made = app.do("add", title="Chem problem set 8", preset="Assignment")["item"]["id"]
    with pytest.raises((FieldError, ValueError)):
        app.do("edit", id=made, duration_min=-15)


def test_the_plan_marks_only_fridays_lengths_as_about(app: App) -> None:
    """Friday has a guess for every to-do now, beside a length of yours too: "~2h" is for the ones it decided."""
    problem_sets(app)
    mine = app.do("add", title="Chem problem set 8", preset="Assignment", duration_min=120)["item"]["id"]
    left = app.do("add", title="Chem problem set 9", preset="Assignment")["item"]["id"]
    app.do("replan")
    about = {b["item_id"]: b["estimated"] for b in app.do("plan")["blocks"]}
    assert (about[mine], about[left]) == (False, True)
    app.do("edit", id=mine, duration_min=None)
    app.do("edit", id=left, duration_min=60)
    app.do("replan")
    about = {b["item_id"]: b["estimated"] for b in app.do("plan")["blocks"]}
    assert (about[mine], about[left]) == (True, False)
