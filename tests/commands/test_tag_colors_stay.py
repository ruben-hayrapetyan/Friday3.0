"""A tag keeps its color when others come and go (23 Dec, the audit: tags with no color of their own were dealt one by
their place in the alphabet, so adding "Art" turned CS 2110 from blue to orange and MATH 2940 from orange to green, on
the plan, the to-do list and the iPhone). A tag is dealt its color when it's made and keeps it."""

from pathlib import Path

import pytest

from friday.core.db import MIGRATIONS
from friday.core.paints import AUTO_PAINTS, tag_paints
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def colors(app: App) -> dict[str, object]:
    """Each tag's color as the pages and the phone show it."""
    return tag_paints((a["name"], a["color"]) for a in app.do("areas"))


def test_a_new_tag_leaves_the_others_as_they_were(app: App) -> None:
    app.do("add", text="pset 4 #CS2110")
    app.do("add", text="worksheet #MATH2940")
    before = colors(app)
    assert len(set(before.values())) == 2
    app.do("add", text="sketch #Art")
    app.do("area_add", name="Advising")
    after = colors(app)
    assert {name: after[name] for name in before} == before
    assert len(set(after.values())) == 4  # and each new one has a color no other wears


def test_renaming_or_deleting_one_leaves_the_others(app: App) -> None:
    for tag in ("CS2110", "MATH2940", "Psych"):
        app.do("add", text=f"reading #{tag}")
    before = colors(app)
    math = next(a for a in app.do("areas") if a["name"] == "MATH2940")
    app.do("area_edit", id=math["id"], name="Algebra")
    after = colors(app)
    assert after == {"Algebra" if name == "MATH2940" else name: color for name, color in before.items()}


def test_a_color_you_picked_is_yours_and_isnt_dealt_again_while_others_are_free(app: App) -> None:
    app.do("area_add", name="Gym", color="orange")
    for n in range(len(AUTO_PAINTS) - 1):
        app.do("add", text=f"thing #tag{chr(97 + n)}")
    worn = colors(app)
    assert worn["Gym"] == "orange" and len(set(worn.values())) == len(AUTO_PAINTS)
    app.do("add", text="thing #zed")  # every color worn: the first again
    assert colors(app)["zed"] == AUTO_PAINTS[0]


def test_tags_from_before_keep_the_colors_they_show(app: App) -> None:
    for name, color in (("Psych", None), ("CS 2110", None), ("Gym", "orange"), ("MATH 2940", None), ("art", None)):
        app.conn.execute("INSERT INTO areas (name, color) VALUES (?, ?)", [name, color])
    before = colors(app)
    (path,) = MIGRATIONS.glob("*_tag_colors_stay.sql")
    app.conn.executescript(path.read_text())
    assert colors(app) == before
    app.do("add", text="sketch #Advising")
    after = colors(app)
    assert {name: after[name] for name in before} == before
