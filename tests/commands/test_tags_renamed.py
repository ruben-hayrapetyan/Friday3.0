"""A tag renamed is the same tag (23 Dec, the audit: what Friday learned of its work, the breaks pausing it and the
suggestions waiting under it went by its name, so a rename lost them all), and one archived can come back."""

import json
from pathlib import Path

import pytest

from friday.core.items import FieldError
from friday.planner.cushion import cushion
from friday.planner.store import load_settings
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now="2026-10-01T09:00")


def tagged(app: App, title: str, minutes: int, tag: str) -> int:
    return app.do("add", title=title, area=tag, duration_min=minutes, due="2026-12-01T17:00")["item"]["id"]


def over_by_half(app: App, tag: str) -> None:
    for n in range(8):
        day = f"2026-10-{n + 1:02d}"
        item = tagged(app, f"Pset {n}", 60, tag)
        app.at(f"{day}T12:00").do("log", id=item, start=f"{day}T09:00", end=f"{day}T10:40")
        app.do("done", id=item)


def cushion_of(app: App, item: int) -> float:
    """How far past your estimate Friday plans it, by its tag as it's called now."""
    tag = next(r["area_id"] for r in app.table("items") if r["id"] == item)
    name = next(r["name"] for r in app.table("areas") if r["id"] == tag)
    return round(cushion(app.conn, name, "Assignment", app.now_utc, load_settings(app.conn, 1), 1, {}), 2)


def area(app: App, name: str) -> int:
    return next(r["id"] for r in app.table("areas") if r["name"] == name)


def test_what_was_learned_of_a_tags_work_follows_its_new_name(app: App) -> None:
    over_by_half(app, "CS 2110")
    new = tagged(app, "Pset 9", 60, "CS 2110")
    before = cushion_of(app, new)
    assert before > 1.3
    app.do("area_edit", id=area(app, "CS 2110"), name="CS2110")
    assert cushion_of(app, new) == before
    assert {c["area"] for c in app.table("completions")} == {"CS2110"}
    app.do("undo", command_id=app.results[-1].command_id)
    assert cushion_of(app, new) == before and {c["area"] for c in app.table("completions")} == {"CS 2110"}


def test_a_break_that_pauses_a_tag_pauses_it_by_its_new_name(app: App) -> None:
    tagged(app, "Pset", 60, "CS 2110")
    pause = {"tags": ["CS 2110", "Errands"]}
    app.do("vacation_add", name="Fall break", start="2026-10-10", end="2026-10-13", pause=pause)
    app.do("settings_set", key="breaks", value=app.do("settings")["breaks"] | {"pause": pause})
    app.do("area_edit", id=area(app, "CS 2110"), name="CS2110")
    assert json.loads(app.table("vacations")[0]["pause"])["tags"] == ["CS2110", "Errands"]
    assert app.do("settings")["breaks"]["pause"]["tags"] == ["CS2110", "Errands"]


def test_a_suggestion_waiting_under_a_tag_is_accepted_under_its_new_name(app: App) -> None:
    tagged(app, "Pset", 60, "CS 2110")
    app.do("document_add", name="note", content="x")
    fields = json.dumps({"title": "Pset 5", "preset": "Assignment", "area": "CS 2110", "due": "2026-10-20T17:00"})
    app.conn.execute(
        "INSERT INTO suggestions (user_id, raw_input_id, command, input, quotes, created_utc) "
        "VALUES (1, 1, 'add', ?, '{}', '2026-10-01T13:00Z')", [fields]
    )  # fmt: skip
    app.do("area_edit", id=area(app, "CS 2110"), name="Data structures")
    app.do("suggestion_accept", id=app.table("suggestions")[-1]["id"])
    assert [r["name"] for r in app.table("areas")] == ["Data structures"]  # not the old one made again
    assert next(i for i in app.table("items") if i["title"] == "Pset 5")["area_id"] == area(app, "Data structures")


def test_a_rule_about_a_tags_work_follows_it_in_its_words_too(app: App) -> None:
    """And at its next strength, made again from those words, it still reaches the tag."""
    tagged(app, "Pset", 60, "CS 2110")
    app.do("rule_add", text="no cs 2110 after 9pm", strength="Prefer")
    app.do("area_edit", id=area(app, "CS 2110"), name="Data structures")
    mine = lambda: next(r for r in app.do("settings")["rules"] if r["name"].startswith("you:"))  # noqa: E731
    assert mine()["scope"] == {"subject": ["Data structures"]} and "data structures" in mine()["reason"].lower()
    app.do("rule_set", name=mine()["name"], strength="Always")
    assert mine()["scope"] == {"subject": ["Data structures"]}


# An archived tag


def test_adding_a_tag_you_archived_brings_it_back(app: App) -> None:
    """It was refused as taken, with nothing in Settings showing it."""
    made = app.do("area_add", name="CS2110", color="sapgreen")["id"]
    app.do("area_edit", id=made, archived=True)
    back = app.do("area_add", name="cs2110")
    assert back == {"id": made, "name": "CS2110", "color": "sapgreen", "archived": False}
    app.do("undo", command_id=app.results[-1].command_id)
    assert app.table("areas")[0]["archived"] == 1


def test_a_tag_renamed_to_an_archived_ones_name_says_so(app: App) -> None:
    app.do("area_edit", id=app.do("area_add", name="CS2110")["id"], archived=True)
    new = app.do("area_add", name="Tag 1")["id"]
    with pytest.raises(FieldError) as refused:
        app.do("area_edit", id=new, name="CS2110")
    assert "archived tag" in str(refused.value) and "area" not in str(refused.value)


def test_a_tag_you_have_is_said_to_be_a_tag(app: App) -> None:
    app.do("area_add", name="CS2110")
    other = app.do("area_add", name="Math")["id"]
    for refused in (lambda: app.do("area_add", name="cs2110"), lambda: app.do("area_edit", id=other, name="CS2110")):
        with pytest.raises(FieldError, match="(?i)a tag called CS2110 exists"):
            refused()
