"""Chained rules (8 Nov: "i don't want to do work between 7:10 am and 7:20 am and i also don't want to work between
7:30 am and 7:40 am", and only the first was read): a rule for each stretch of the day, previewed together and added in
one command that one Undo takes back; and two whens joined in one sentence. Glass box on the grammar's split, black box
through the commands."""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from friday.core.rule_text import read_all, sentence
from tests.commands.helpers import App, new_app

YOURS = "i don't want to do work between 7:10 am and 7:20 am and i also don't want to work between 7:30 am and 7:40 am"


@pytest.mark.parametrize(
    ("text", "rules"),
    [
        (YOURS, ["No work between 7:10am and 7:20am", "No work between 7:30am and 7:40am"]),
        ("no work between 7:10 and 7:20 am and between 7:30 and 7:40 am",
         ["No work between 7:10am and 7:20am", "No work between 7:30am and 7:40am"]),
        ("no work 7:10-7:20am and 7:30-7:40am on weekdays",
         ["No work between 7:10am and 7:20am on weekdays", "No work between 7:30am and 7:40am on weekdays"]),
        ("no work between 7 and 8 am on mondays and between 9 and 10 am on fridays",
         ["No work between 7am and 8am on Mon", "No work between 9am and 10am on Fri"]),
        ("I strongly prefer no work 1-2pm, 5-6pm and 9-10pm",
         ["No work between 1pm and 2pm", "No work between 5pm and 6pm", "No work between 9pm and 10pm"]),
        ("work between 9am and 5pm", ["Work between 9am and 5pm"]),  # one stretch: one rule, as before
        ("keep sunday free and go easy on saturday", []),  # two rules of other kinds: still for the AI
    ],
)  # fmt: skip
def test_a_rule_for_each_stretch(text: str, rules: list[str]) -> None:
    assert [sentence(r) for r in read_all(text)[0]] == rules


def test_the_strongest_word_holds_for_all() -> None:
    assert read_all("never work from 12 to 1pm or from 6 to 7pm")[1] == "Always"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def test_previewed_together_and_added_in_one_undo(app: App) -> None:
    before = len(app.do("rules"))
    preview = app.do("rule_read", text=YOURS)
    assert [preview["sentence"], *(a["sentence"] for a in preview["also"])] == [
        "No work between 7:10am and 7:20am", "No work between 7:30am and 7:40am",
    ]  # fmt: skip
    added = app.full("rule_add", payload={"text": YOURS})
    assert added.result["message"].startswith("Added 2 rules")
    mine = [r["sentence"] for r in app.do("rules") if r["name"].startswith("you:")]
    assert mine == ["No work between 7:10am and 7:20am", "No work between 7:30am and 7:40am"]
    app.do("undo", command_id=added.command_id)
    assert len(app.do("rules")) == before


# 24 Dec, the user's answer: "Keep evenings and weekends free" makes the two rules, rather than asking what is meant.
BOTH = ["Keep every day 5pm–10pm free", "Keep weekends free"]


def mine(app: App) -> list[str]:
    return [r["sentence"] for r in app.do("rules") if r["name"].startswith("you:")]


def test_evenings_and_weekends_are_two_rules_named_in_the_message_and_one_undo(app: App) -> None:
    before = app.do("rules")
    preview = app.do("rule_read", text="Keep evenings and weekends free")
    assert [preview["sentence"], *(a["sentence"] for a in preview["also"])] == BOTH
    added = app.full("rule_add", payload={"text": "Keep evenings and weekends free", "strength": "Always"})
    assert added.result["message"] == f"Added 2 rules: {BOTH[0]}; {BOTH[1]}"
    assert mine(app) == BOTH and {r["strength"] for r in app.do("rules") if r["sentence"] in BOTH} == {"Always"}
    app.do("undo", command_id=added.command_id)
    assert app.do("rules") == before


@pytest.mark.parametrize("have", [0, 1])
def test_the_one_you_dont_have_is_added_and_the_other_named(app: App, have: int) -> None:
    """25 Dec, the user's yes: with one of the two there already, the sentence was refused whole."""
    app.do("rule_add", text=BOTH[have])
    before, new = app.do("rules"), BOTH[1 - have]
    preview = app.do("rule_read", text="keep evenings and weekends free")
    each = [preview, *preview["also"]]
    assert [r["sentence"] for r in each] == BOTH and [r["have"] for r in each] == [n == have for n in range(2)]
    added = app.full("rule_add", payload={"text": "keep evenings and weekends free"})
    assert added.result["message"] == f"Added: {new}. You already have “{BOTH[have]}”"
    assert sorted(mine(app)) == sorted(BOTH)  # one of each (30 Nov: "two of the same rule")
    app.do("undo", command_id=added.command_id)
    assert app.do("rules") == before


def test_one_of_them_switched_off_is_said_to_be(app: App) -> None:
    app.do("rule_add", text="keep weekends free")
    name = next(r["name"] for r in app.do("rules") if r["name"].startswith("you:"))
    app.do("rule_set", name=name, enabled=False)
    said = app.do("rule_add", text="keep evenings and weekends free")["message"]
    assert said == f"Added: {BOTH[0]}. You already have “{BOTH[1]}”, switched off: switch it on in your rules"


def test_with_both_there_it_is_refused_and_nothing_changes(app: App) -> None:
    app.do("rule_add", text="keep evenings and weekends free")
    before = app.do("rules")
    with pytest.raises(FieldError, match=f"Friday already has these rules: “{BOTH[0]}” and “{BOTH[1]}”"):
        app.do("rule_add", text="keep evenings and weekends free")
    assert app.do("rules") == before


def test_several_stretches_the_same_way(app: App) -> None:
    app.do("rule_add", text="no work between 7:30 and 7:40 am")
    assert app.do("rule_add", text=YOURS)["message"] == (
        "Added: No work between 7:10am and 7:20am. You already have “No work between 7:30am and 7:40am”"
    )


def test_one_rule_you_have_is_refused_as_before(app: App) -> None:
    app.do("rule_add", text="keep weekends free")
    assert app.do("rule_read", text="keep weekends free")["have"]
    with pytest.raises(FieldError, match=f"Friday already has this rule: “{BOTH[1]}”"):
        app.do("rule_add", text="keep weekends free")
    assert mine(app) == [BOTH[1]]


def test_an_edit_is_one_of_them(app: App) -> None:
    app.do("rule_add", text="keep evenings free")
    name = next(r["name"] for r in app.do("rules") if r["name"].startswith("you:"))
    with pytest.raises(FieldError, match="more than one rule"):
        app.do("rule_edit", name=name, text="keep evenings and weekends free")
    assert mine(app) == [BOTH[0]]


def test_fields_you_set_yourself_make_it_one_rule(app: App) -> None:
    """The fields under a reading are one rule's: changing them is about the first."""
    out = app.do("rule_read", text=YOURS, overrides='{"days": ["mon"]}')
    assert out["also"] == [] and out["reading"]["days"] == ["mon"]
