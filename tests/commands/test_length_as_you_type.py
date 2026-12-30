"""The add box's length as you type (24 Dec, change 7: "~3h: 2h to 4h"): Friday's own guess, the very one the to-do gets
when it's added, for the kind and tag the box shows, picked or read."""

import time
from pathlib import Path
from typing import Any

import pytest

from tests.commands.helpers import App, new_app
from tests.commands.test_friday_decides import finish


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, now="2026-10-01T09:00")
    app.do("area_add", name="CHEM 2090")
    return app


def said(app: App, text: str, **box: Any) -> dict[str, Any] | None:
    return app.do("parse", text=text, **box)["guess"]


def test_what_it_says_is_what_the_to_do_gets(app: App) -> None:
    for n in range(4):
        finish(app, f"Chem problem set {n + 1}", 200)
    for text in ("Chem problem set 8 due fri", "chem problems 1-8 due fri", "read pp. 40-72 #chem", "email the dean"):
        guess, made = said(app, text), app.do("add", text=text)["item"]
        assert guess is not None
        assert (guess["minutes"], guess["detail"]) == (made["duration_min"], made["estimate"]), text


def test_with_the_kind_and_tag_you_picked_in_the_box(app: App) -> None:
    app.do("add", title="Lab notes", preset="Reading")
    for box in ({"preset": "Reading"}, {"preset": "Assignment", "area": "CHEM 2090"}, {"preset": None, "area": None}):
        guess = said(app, "lab report 5 pages", **box)
        made = app.do("add", text="lab report 5 pages", **{k: v for k, v in box.items() if v})["item"]
        assert guess is not None and guess["minutes"] == made["duration_min"], box


def test_a_length_typed_an_event_or_open_ended_work_has_none_to_show(app: App) -> None:
    assert said(app, "chem lab report ~4h") is None
    assert said(app, "dentist sat 3pm") is None
    assert said(app, "guitar /side-project") is None and said(app, "  ") is None


def test_friday_decides_picked_over_a_length_in_the_line(app: App) -> None:
    guess = said(app, "chem lab report ~4h", friday_decides=True)
    made = app.do("add", text="chem lab report ~4h", duration_min=None)["item"]
    assert guess is not None and guess["minutes"] == made["duration_min"]


def test_its_sections_tag_unless_the_line_says_one(app: App) -> None:
    for n in range(3):
        finish(app, f"Reading ch {n}", 300, "Reading", area="Chemistry")
    in_section = said(app, "reading ch 9", section_area="Chemistry")
    assert in_section is not None and in_section["minutes"] > 200  # as those took, not a Reading's usual
    line = "reading ch 9 #chemistry"
    assert in_section == said(app, line) == said(app, line, section_area="Else")
    assert app.do("add", text=line)["item"]["duration_min"] == in_section["minutes"]


def test_the_deadline_changes_nothing(app: App) -> None:
    assert said(app, "chem problems 1-8") == said(app, "chem problems 1-8 due fri")


def test_two_hundred_timed_dont_slow_typing(app: App) -> None:
    """Each letter typed asks. After the first, which reads what was timed, it's as quick as reading the line. By its
    own work: beside five others on a busy machine the first once waited nine seconds for its turn (26 Dec)."""
    for n in range(200):
        finish(app, f"{['Chem problem set', 'Reading ch', 'Lab report', 'Essay draft'][n % 4]} {n}", 30 + 7 * (n % 40))
    began = time.process_time()
    said(app, "chem problems 1-8")
    first = time.process_time() - began
    began = time.process_time()
    for n in range(20):
        said(app, f"chem problems 1-{n + 2} due fri")
    each = (time.process_time() - began) / 20
    print(f"first {first * 1000:.0f} ms, then {each * 1000:.0f} ms each")
    assert first < 1.0 and each < 0.06


def test_a_tag_said_by_its_name_shows_in_the_box_and_is_what_the_to_do_gets(app: App) -> None:
    """25 Dec, the user's yes: "CHEM" is enough for CHEM 2090 when no other tag starts with it."""
    text = "CHEM problems 1-8 due fri"
    assert app.do("parse", text=text)["fields"]["area"] == "CHEM 2090"
    assert app.do("add", text=text)["item"]["area"] == "CHEM 2090"
    app.do("area_add", name="CHEM 3570")
    assert "area" not in app.do("parse", text=text)["fields"]
    assert app.do("add", text=text)["item"]["area"] is None


@pytest.mark.parametrize(
    "text", ["CHEM problems 1-8 due fri", "CHEM 2090 A5 due fri", "problems 1-8 #chem2090 due fri"]
)
def test_no_tag_picked_in_the_box_is_no_tag(app: App, text: str) -> None:
    """25 Dec: the tag the title names came back on what was added with No tag picked. "" says it's picked."""
    for n in range(4):
        finish(app, f"Problems {n + 1}", 200, area="CHEM 2090")
    guess, made = said(app, text, area=""), app.do("add", text=text, area="")["item"]
    assert made["area"] is None
    assert guess is not None and guess["minutes"] == made["duration_min"]
    assert app.do("add", text="dentist sat 3pm", area="")["item"]["area"] is None
    assert app.do("add", text=text)["item"]["area"] == "CHEM 2090"  # nothing picked: read as ever
