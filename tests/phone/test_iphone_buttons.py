"""Every button on Friday for iPhone says it was pressed, the moment it is (17 Dec, the owner, on the Meals & sleep tab:
"when i ... click a button there is no like notion that i clicked it, i just have to wait and see a response ... you
know how the shading instantaneously shifts for a little to indicate a click"). In a scrolling page iOS holds a
button's pressed look back on a quick tap, so a plain button showed nothing and a bordered one next to nothing: each
now flashes as it's tapped and ticks (a light haptic). Read from the app's sources: a plain button wears Pressable,
which dims it while pressed and holds that a moment after; a bordered or filled one has tapFeedback() on it."""

import re
from pathlib import Path

SOURCES = Path(__file__).resolve().parents[2] / "iPhone" / "Sources"
SYSTEM_STYLE = re.compile(r"\.buttonStyle\(\.(bordered|borderedProminent)\)|\.prominent\(\)")


def files() -> dict[str, list[str]]:
    return {f.name: f.read_text().splitlines() for f in sorted(SOURCES.glob("*.swift"))}


def test_no_button_is_plain_without_a_pressed_look() -> None:
    plain = [f"{name}:{n + 1}" for name, lines in files().items() for n, line in enumerate(lines)
             if ".buttonStyle(.plain)" in line]  # fmt: skip
    assert plain == [], f"a plain button shows no press: use .buttonStyle(Pressable()) at {plain}"


def test_every_bordered_or_filled_button_flashes_and_ticks_when_tapped() -> None:
    missing = []
    for name, lines in files().items():
        for n, line in enumerate(lines):
            if SYSTEM_STYLE.search(line) and "func prominent" not in line:
                near = " ".join(lines[max(0, n - 2) : n + 4])
                if ".tapFeedback()" not in near:
                    missing.append(f"{name}:{n + 1}")
    assert missing == [], f"no flash or tick on tap at {missing}"


def test_the_pressed_look_is_one_kind_everywhere() -> None:
    look = (SOURCES / "Look.swift").read_text()
    assert "struct Pressable: ButtonStyle" in look and "func tapFeedback()" in look
    assert ".sensoryFeedback(" in look  # the tick
