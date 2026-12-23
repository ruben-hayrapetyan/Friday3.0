"""Kinds you add and delete (M12b): deleting moves its items, series, priority place, buffer and calendars."""

import json
import re
from pathlib import Path

import pytest

from friday.commands.kinds import MADE_AS, READ_INTO
from friday.core.items import FieldError
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def test_a_new_kind_starts_as_a_copy_and_names_are_unique(app: App) -> None:
    app.do("kind_add", name="Lab report", like="Assignment")
    assert app.do("settings")["presets"]["Lab report"] == app.do("settings")["presets"]["Assignment"]
    with pytest.raises(FieldError, match="already"):
        app.do("kind_add", name="lab REPORT", like="Errand")


def test_deleting_a_kind_moves_what_used_it(app: App) -> None:
    errand = app.do("add", title="post office", preset="Errand", due="2026-10-23T17:00")["item"]["id"]
    app.do("add", title="groceries", preset="Errand", every="sat")
    app.do("settings_set", key="kind_order", value=["Errand", "Assignment"])
    app.conn.execute(
        "INSERT INTO sources (user_id, kind, name, config) VALUES (1, 'gcal', 'Errands', ?)",
        [json.dumps({"kind": "Errand"})],
    )
    app.do("kind_remove", name="Errand", move_to="Chore")
    assert "Errand" not in app.do("settings")["presets"]
    assert app.do("settings")["kind_order"] == ["Assignment"]
    assert {i["preset"] for i in app.table("items") if i["id"] == errand or i["series_id"]} == {"Chore"}
    assert json.loads(app.table("series")[0]["template"])["preset"] == "Chore"
    assert json.loads(app.table("sources")[0]["config"])["kind"] is None


def test_kinds_reading_depends_on_and_kinds_a_rule_names_stay(app: App) -> None:
    with pytest.raises(FieldError, match="read into"):
        app.do("kind_remove", name="Class", move_to="Event")
    app.do("rule_add", text="no errands after 8pm")
    with pytest.raises(FieldError, match="rule"):
        app.do("kind_remove", name="Errand", move_to="Chore")


@pytest.mark.parametrize("name", ["Project", "Goal", "Routine"])
def test_kinds_friday_makes_things_as_stay(app: App, name: str) -> None:
    """23 Dec, the audit: with Project deleted, a new project from a template ended in "no preset named 'Project'";
    Goal is an ongoing project, and Routine is what tells a meal from work."""
    with pytest.raises(FieldError, match=f"Friday makes .* so {name} stays"):
        app.do("kind_remove", name=name, move_to="Chore")
    assert name in app.do("settings")["presets"]


@pytest.mark.parametrize("gone", [("Work task",), ("Project",), ("Goal",), ("Project", "Goal", "Routine", "Work task")])
def test_what_friday_makes_takes_the_nearest_kind_when_its_own_is_gone(app: App, gone: tuple[str, ...]) -> None:
    """Kinds deleted before 23 Dec, when these could be, and Work task, which still can."""
    kept = {k: v for k, v in app.do("settings")["presets"].items() if k not in gone}
    app.do("settings_set", key="presets", value=kept)
    app.do("settings_set", key="school", value=False)  # then a template's steps are work tasks
    app.do("template_apply", template="Presentation", title="Club talk", hours=3, due="2026-11-20T17:00")
    app.do("ongoing_add", title="Guitar", hours_per_week=2)
    made = {i["title"]: i["preset"] for i in app.table("items")}
    assert {"Club talk", "Guitar"} <= set(made) and not set(made.values()) & set(gone)
    assert set(made.values()) <= set(kept)


def test_the_page_offers_no_delete_for_the_kinds_that_stay() -> None:
    page = (Path(__file__).parents[2] / "web/src/settings/TagsKinds.tsx").read_text()
    listed = {
        name: set(re.findall(r'"([^"]+)"', re.search(rf"const {name} = (\[[^\]]*\])", page)[1]))  # type: ignore[index]
        for name in ("READ_INTO", "MADE_AS")
    }
    assert listed == {"READ_INTO": set(READ_INTO), "MADE_AS": set(MADE_AS)}


@pytest.mark.parametrize("to", ["Event", "Class", "Exam"])
def test_to_dos_never_become_a_kind_that_needs_a_time(app: App, to: str) -> None:
    """23 Dec, the audit: an errand moved to Event was an event with no time, still planned as an errand."""
    app.do("add", title="call mom", preset="Errand", due="2026-10-23T17:00")
    with pytest.raises(FieldError, match=f"{to} is for things at a set time"):
        app.do("kind_remove", name="Errand", move_to=to)
    assert "Errand" in app.do("settings")["presets"]


def test_repeating_to_dos_never_become_one_either(app: App) -> None:
    app.do("series_add", title="groceries", preset="Errand", every="sat", duration_min=30)
    app.conn.execute("DELETE FROM items")
    with pytest.raises(FieldError, match="is for things at a set time"):
        app.do("kind_remove", name="Errand", move_to="Event")


def test_a_kind_nothing_uses_or_one_with_times_can_become_one(app: App) -> None:
    app.do("kind_add", name="Rehearsal", like="Event")
    app.do("add", title="Run-through", preset="Rehearsal", start="2026-10-20T10:00", end="2026-10-20T10:30")
    app.do("kind_remove", name="Rehearsal", move_to="Event")
    assert [i["preset"] for i in app.table("items")] == ["Event"]
    app.do("kind_remove", name="Errand", move_to="Event")


def test_open_to_dos_take_the_new_kinds_ways(app: App) -> None:
    """As changing one to-do's kind does: what it had from the old kind follows the new one, what you set stays."""
    app.do("add", title="post office", preset="Errand", due="2026-10-23T17:00")  # an errand is done in one sitting
    app.do("add", title="bank", preset="Errand", due="2026-10-23T17:00", energy="deep")
    done = app.do("add", title="dry cleaning", preset="Errand", due="2026-10-23T17:00")["item"]["id"]
    app.do("done", id=done)
    app.do("kind_remove", name="Errand", move_to="Assignment")  # and an assignment in several
    now = {i["title"]: (i["preset"], i["shape"]) for i in app.table("items")}
    assert now == {
        "post office": ("Assignment", "split"),
        "bank": ("Assignment", "split"),
        "dry cleaning": ("Assignment", "one_sitting"),  # done: as it was
    }
    assert next(i["energy"] for i in app.table("items") if i["title"] == "bank") == "deep"


def test_suggestions_waiting_in_the_inbox_move_with_a_deleted_kind(app: App) -> None:
    app.do("document_add", name="note", content="x")
    app.conn.execute(
        "INSERT INTO suggestions (user_id, raw_input_id, command, input, quotes, created_utc) VALUES "
        "(1, 1, 'add', '{\"title\": \"RA application\", \"preset\": \"Errand\"}', '{}', '2026-10-19T13:00Z')"
    )
    app.do("kind_remove", name="Errand", move_to="Chore")
    assert json.loads(app.table("suggestions")[-1]["input"])["preset"] == "Chore"


def test_a_new_kind_needs_a_name_and_a_kind_to_copy(app: App) -> None:
    with pytest.raises(FieldError, match="give it a name"):
        app.do("kind_add", name="  ", like="Assignment")
    with pytest.raises(FieldError, match="no kind called Homework"):
        app.do("kind_add", name="Lab report", like="Homework")


def test_deleting_needs_a_kind_that_exists_and_another_to_move_to(app: App) -> None:
    with pytest.raises(FieldError, match="no kind called Homework"):
        app.do("kind_remove", name="Homework", move_to="Chore")
    with pytest.raises(FieldError, match="pick another kind"):
        app.do("kind_remove", name="Errand", move_to="Errand")


def test_deleting_a_kind_drops_its_buffer(app: App) -> None:
    rules = app.do("settings")["rules"]
    for r in rules:
        if r["type"] == "buffer":
            r["params"]["by_preset"] = {"Errand": "1d", "Chore": "2h"}
    app.do("settings_set", key="rules", value=rules)
    app.do("kind_remove", name="Errand", move_to="Chore")
    (buffer,) = [r for r in app.do("settings")["rules"] if r["type"] == "buffer"]
    assert buffer["params"]["by_preset"] == {"Chore": "2h"}


# 23 Dec, the audit: a kind called "Lab_report" could be made and then never used: "no preset named 'Lab_report'". The
# underscore a line's "/lab_report" stands for a space was taken out of what was typed and not of the kind's name.
@pytest.mark.parametrize("typed", ["Lab_report", "lab_report", "lab report", "LAB REPORT"])
def test_a_kind_with_an_underscore_in_its_name_can_be_used(app: App, typed: str) -> None:
    app.do("kind_add", name="Lab_report", like="Assignment")
    item = app.do("add", title="Titration", preset=typed, due="2026-10-23T17:00")["item"]
    assert item["preset"] == "Lab_report"


def test_a_line_names_a_kind_with_an_underscore(app: App) -> None:
    app.do("kind_add", name="Lab_report", like="Assignment")
    assert app.do("add", text="titration /lab_report due fri")["item"]["preset"] == "Lab_report"


def test_of_two_kinds_an_underscore_apart_each_is_itself(app: App) -> None:
    app.do("kind_add", name="Lab report", like="Assignment")
    app.do("kind_add", name="Lab_report", like="Errand")
    for name in ("Lab report", "Lab_report"):
        assert app.do("add", title="Titration", preset=name, due="2026-10-23T17:00")["item"]["preset"] == name


def test_a_suggestion_of_such_a_kind_has_that_kinds_length(app: App) -> None:
    app.do("kind_add", name="Lab_report", like="Assignment")
    app.do("document_add", name="n.txt", content="x")
    app.conn.execute(
        "INSERT INTO suggestions (user_id, raw_input_id, command, input, quotes, created_utc) VALUES "
        '(1, 1, \'add\', \'{"title": "Titration", "preset": "Lab_report", "due": "2026-10-23T17:00"}\', \'{}\', '
        "'2026-10-19T13:00Z')"
    )
    (waiting,) = app.do("inbox")["suggestions"]
    assert waiting["guess_min"] == app.do("settings")["presets"]["Lab_report"]["duration_units"] * 15
