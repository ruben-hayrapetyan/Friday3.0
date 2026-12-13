"""Two rules that say the same thing are twins (30 Nov, a tester's notes: “Exam prep is spread over the days before the
exam, not crammed into one” clashes with “Spread exam prep over several days”, "why were there two of the same rule -
no idea", and the explanation "spits a lot of dates at you"). Twins never clash, adding a twin is refused with the rule
it repeats, and a clash's days are said in a few words when there are many."""

from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from friday.core.items import FieldError
from friday.core.settings import RuleSpec
from friday.planner.contradictions import twins
from friday.planner.views import clash_of, few_days
from tests.commands.helpers import App, new_app

BUILT_IN = RuleSpec(type="spread", name="exam_prep_spread", weight=3.0, scope={"preset": ["Exam prep"]})
YOURS = RuleSpec(type="spread", name="you:spread-exam-prep", weight=3.0, scope={"preset": "Exam prep"},
                 reason="Spread exam prep over several days")  # fmt: skip


def test_the_same_kind_for_the_same_work_is_a_twin_whatever_its_strength_or_name() -> None:
    assert twins(BUILT_IN, YOURS)
    assert twins(BUILT_IN, YOURS.model_copy(update={"weight": 9.0}))
    assert not twins(BUILT_IN, YOURS.model_copy(update={"scope": {"preset": "Reading"}}))
    assert not twins(BUILT_IN, YOURS.model_copy(update={"type": "cluster"}))
    assert not twins(BUILT_IN, YOURS.model_copy(update={"params": {"before_due": False}}))


def plan(by_day: dict[str, dict[str, int]]) -> SimpleNamespace:
    return SimpleNamespace(report={"rule_totals_by_day": by_day, "late_hours": {}}, blocks=[])


def test_twins_never_clash() -> None:
    """Weighed 20 times over, the built-in spread kept better and its twin paid: the search's noise, not a clash."""
    snapshot = SimpleNamespace(settings={"rules": (BUILT_IN, YOURS)}, items=[])
    before = plan({"2026-12-01": {"exam_prep_spread": 100, "you:spread-exam-prep": 100}})
    after = plan({"2026-12-01": {"exam_prep_spread": 100, "you:spread-exam-prep": 300}})
    assert clash_of(snapshot, "exam_prep_spread", before, after) is None


def test_a_real_rival_still_clashes() -> None:
    other = RuleSpec(type="chunk_cost", name="chunk_cost", weight=1.0)
    snapshot = SimpleNamespace(settings={"rules": (BUILT_IN, other)}, items=[])
    before = plan({"2026-12-01": {"exam_prep_spread": 100, "chunk_cost": 100}})
    after = plan({"2026-12-01": {"exam_prep_spread": 100, "chunk_cost": 300}})
    found = clash_of(snapshot, "exam_prep_spread", before, after)
    assert found is not None and found.other == "chunk_cost"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def test_adding_a_twin_says_friday_has_it(app: App) -> None:
    with pytest.raises(FieldError, match="Friday already has this rule: “Exam prep is spread over the days before"):
        app.do("rule_add", text="Spread exam prep over several days")
    assert not [r for r in app.do("rules") if r["name"].startswith("you:")]


def test_a_twin_of_one_switched_off_says_to_switch_it_on(app: App) -> None:
    app.do("rule_set", name="exam_prep_spread", enabled=False)
    with pytest.raises(FieldError, match="switched off: switch it on in your rules"):
        app.do("rule_add", text="Spread exam prep over several days")


def test_a_rule_for_other_work_is_added(app: App) -> None:
    app.do("rule_add", text="Spread essays over several days")
    assert [r["sentence"] for r in app.do("rules") if r["name"].startswith("you:")] == [
        "Spread essays over several days"
    ]


def test_many_days_are_said_in_few_words() -> None:
    today = date(2026, 11, 29)
    days = [date(2026, 12, d) for d in (2, 3, 6, 7, 8, 9, 10)]
    assert few_days(days, today) == "7 days from Wed to Thu, Dec 10"
    assert few_days(days[:3], today) == "Wed, Thu and Sun, Dec 6"  # a week on: its date too
    assert few_days(days[:1], today) == "Wed"
