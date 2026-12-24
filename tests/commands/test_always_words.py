"""What Always does with a rule is said as the plan does it (24 Dec, the user's answer: "At most 2 h a day" at Always
said it "never bends", and the plan went past it when work would be late). Hours ruled out never bend; a limit, a
lighter day, finishing early, spreading and the rest give way to a deadline, and say so. The plan is as it was."""

from pathlib import Path

import pytest

from friday.commands.rules import EFFECT
from friday.engine.rules import build_rules
from friday.planner.service import replan
from tests.commands.helpers import App, new_app

NEVER = ". It never bends."
NIGHT = ". It never bends before an event you go to."  # an optional one skipped for work frees its night before too
LATE = ". Always holds it hardest, but it still gives way when work would be late."
LATE_OR_FULL = (
    ". Always holds it hardest, but it still gives way when work would be late, or a day too full or too late."
)


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


SENTENCES = [
    ("no work after 10pm", NEVER),
    ("reading between 9 and 11am on saturdays", NEVER),
    ("no work on sundays", NEVER),
    ("keep saturday mornings free", NEVER),
    ("no work after 10pm the night before climbing club", NIGHT),
    ("run laundry only while i'm working", NEVER),
    ("at least 7 hours of sleep a night", NEVER),
    ("at most 4 hours a day", LATE),
    ("keep friday evenings lighter", LATE),
    ("finish readings 2 days early", LATE_OR_FULL),
    ("spread my essays over several days", LATE_OR_FULL),
    ("keep problem sets on few days", LATE_OR_FULL),
    ("reading right after class", LATE_OR_FULL),
    ("exam prep as close to the exam as possible", LATE_OR_FULL),
    ("put small tasks in small gaps and big ones in long blocks", LATE_OR_FULL),
]


@pytest.mark.parametrize(("text", "said"), SENTENCES)
def test_always_says_what_it_does_with_each_kind_of_rule(app: App, text: str, said: str) -> None:
    found = app.do("rule_read", text=text)
    assert found["reading"] is not None, text
    assert found["holds"]["Always"] == said
    assert found["holds"]["Prefer"] == found["holds"]["Strongly"]
    assert found["holds"]["Prefer"] in (", unless it has to.", ", unless work would be late.")  # as they were


@pytest.mark.parametrize("text", [t for t, _ in SENTENCES])
def test_only_a_wall_is_said_never_to_bend(app: App, text: str) -> None:
    """Against the rule itself: what the engine forbids never bends, what it prices does."""
    app.do("rule_add", text=text, strength="Always")
    raw = next(r for r in app.do("settings")["rules"] if r["name"].startswith("you:"))
    [rule] = build_rules([{k: v for k, v in raw.items() if k != "enabled"}])
    # close_to_due rules out only the buffer you name, none here
    wall = rule.has_forbid and rule.type != "close_to_due"
    assert wall == (app.do("rule_read", text=text)["holds"]["Always"] in (NEVER, NIGHT))


def test_a_buffer_you_name_never_bends_and_how_close_it_comes_does(app: App) -> None:
    found = app.do("rule_read", text="exam prep as close to the exam as possible with a day of buffer")
    assert found["holds"]["Always"] == f". The buffer never bends{LATE_OR_FULL.replace('it still', 'the rest still')}"


def test_a_rule_with_no_strength_to_pick_says_nothing_of_one(app: App) -> None:
    for text in ("take it easy on weekends", "gym is optional", "focus on exams 3 days before", "never skip lunch"):
        assert app.do("rule_read", text=text)["holds"] == {}, text


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("if math homework is overdue, it must be done before sunday", "."),
        ("if exam prep doesn't all fit, cut every exam's prep evenly", "."),
        ("at least 7 days between laundry", ". When that would make one late, it's planned closer."),
    ],
)
def test_a_rule_held_the_same_at_any_strength_says_the_same(app: App, text: str, said: str) -> None:
    """ "Never on a later day, unless it has to", and laundry's days apart "never bends"."""
    found = app.do("rule_read", text=text)
    assert found["effect"] and found["holds"] == dict.fromkeys(("Prefer", "Strongly", "Always"), said)


def test_the_plan_goes_past_a_daily_limit_at_always_for_a_deadline_and_it_shows(app: App) -> None:
    app.do("rule_add", text="at most 2 hours a day", strength="Always")
    essay = app.do("add", title="Essay", duration_min=360, due="2026-10-19T22:00", firmness="hard")["item"]["id"]
    replan(app.conn, app.now_utc)
    blocks = app.do("item", id=essay)["blocks"]
    assert blocks and all(b["end"] <= "2026-10-19T22:00" for b in blocks)
    rule = next(r for r in app.do("rules") if r["name"].startswith("you:"))
    assert rule["strength"] == "Always" and rule["violated"] == ["2026-10-19"]


def test_deadlines_first_says_which_rules_still_hold() -> None:
    """ "Only your sleep, your daily limit and rules set to Always hold": most rules set to Always don't."""
    said = EFFECT["late_work"]
    assert "rules set to Always" not in said
    assert "hours set to Always" in said and "the meals you never skip" in said
