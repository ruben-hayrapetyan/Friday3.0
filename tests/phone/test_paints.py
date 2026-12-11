"""Which paint each tag and kind wears (src/friday/core/paints.py), as the Mac's pages decide it: the shared case in
tests/phone/paints.json, which the web's own test checks too (web/src/theme/paints.agreement.test.ts), and the rules
one by one."""

import json
from pathlib import Path

import pytest

from friday.core.paints import AUTO_PAINTS, KIND_PAINT, hex_hue, kind_paints, tag_paint, tag_paints, taken_paints

SHARED = json.loads((Path(__file__).parent / "paints.json").read_text())
CASES = SHARED["cases"]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_shared_case_as_the_web_has_it(case: dict) -> None:
    assert tag_paints((name, color) for name, color in case["areas"]) == case["tags"]
    assert kind_paints(taken_paints(case["categories"], case["calendar_colors"])) == case["kinds"]


def test_a_tag_its_own_pigment_a_hue_gray_or_dealt_in_order() -> None:
    assert tag_paint("violet", 3) == "violet"
    assert (tag_paint("0", 0), tag_paint("359", 0), tag_paint("720", 0)) == (0, 359, 0)
    assert tag_paint("n", 5) == "n"
    assert [tag_paint(None, i) for i in range(10)] == [*AUTO_PAINTS, AUTO_PAINTS[0]]
    assert tag_paint("", 1) == AUTO_PAINTS[1] and tag_paint("vermilion", 2) == AUTO_PAINTS[2]
    assert tag_paint("1234", 0) == AUTO_PAINTS[0] and tag_paint("#12345", 0) == AUTO_PAINTS[0]  # not a hue, not a hex
    assert tag_paint("#ABCDEF", 0) == hex_hue("#abcdef")


@pytest.mark.parametrize(("hex_color", "hue"), SHARED["hex_hues"].items())
def test_a_hex_colors_hue_as_the_web_has_it(hex_color: str, hue: int) -> None:
    """Dark channels (the linear part of sRGB), pinks by 360, one rounded up to 360 itself, as the web's Math.round."""
    assert hex_hue(hex_color) == hue


def test_a_hex_colors_hue() -> None:
    assert (hex_hue("#ff0000"), hex_hue("#00ff00"), hex_hue("#0000ff")) == (29, 142, 264)
    assert hex_hue("#000000") == 0  # no hue at all: as the web's atan2(0, 0); a gray's rounding: the shared case


def test_kinds_give_way_to_paints_events_wear_never_to_each_other() -> None:
    assert kind_paints(set()) == KIND_PAINT
    moved = kind_paints({"violet", "purple", "blue", "graphite"})
    assert moved["Side project"] == "pink" and moved["Habit"] == "orange" and moved["Maybe"] == "sapgreen"
    assert moved["Work task"] == "blue"  # every spare gone: it keeps its own
    assert len({moved[k] for k in ("Side project", "Habit", "Maybe")}) == 3
    assert kind_paints({"green", "yellow", "manganese"})["Assignment"] == "green"  # yours: never moved
    assert taken_paints(["purple", None, ""], {"A": "blue"}) == {"purple", "blue"}
