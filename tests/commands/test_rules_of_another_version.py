"""A rule saved by a newer Friday, opened by an older one (24 Dec, the second audit: leaving the test users offered
0.8.2.0, which stopped planning for good on a rule of a shape it doesn't know, saying only that a plan couldn't be
made). That version isn't offered while your data holds one, and this one goes on planning without such a rule."""

from dataclasses import fields
from pathlib import Path
from typing import Any

import pytest

from friday.commands import updates
from friday.core.items import FieldError
from friday.engine.rules import RULE_TYPES, EventScope, Scope
from friday.planner.service import replan
from tests.commands.helpers import App, new_app

# Every rule's scope and params as 0.8.2 reads them (its src/friday/engine/rules): anything else stops its planning.
OF_0_8_2 = frozenset(
    """
    events.event_kind events.tags events.title scope.amount scope.area scope.dated scope.energy
    scope.except_preset scope.firmness scope.preset scope.project scope.subject scope.tags scope.title
    scope.title_regex after_event.cap after_event.events after_event.measure_from after_event.on_days_without
    after_event.slope batch_by_day.by before_event.after before_event.price before_event.skip_days
    before_event.titles break_days.dates buffer.by_area buffer.by_preset buffer.minutes close_to_due.buffer_min
    close_to_due.cap_days close_to_due.inside close_to_due.per_day cluster.per_day daily_load.days
    daily_load.threshold deep_run.threshold elastic_shortfall.gentle elastic_shortfall.steep even_load.floor
    finish_early.days fit_gaps.price late_night.a late_night.after_midnight late_night.b late_night.before_bed_h
    late_night.debt_factor late_night.evening late_night.gradient_start late_night.midnight late_night.morning
    late_night.morning_min late_night.night_before late_night.part late_tasks.hours late_tasks.square_hours
    late_work.overflow_extra_hours meal_window.price minimize_changes.preferred_multiplier
    minimize_changes.which open_value.curve pacing.ahead pacing.behind pin_hold.price reserve.days
    reserve.days_except reserve.end reserve.free reserve.start runs_while_working.meal_slots
    runs_while_working.meals runs_while_working.price runs_while_working.sleep skippable.ahead skippable.given
    skippable.kept skippable.price skippable.titles sleep_min.days sleep_min.hours sleep_min.price
    soft_late.overflow_extra_hours spread.before_due target_shortfall.curve time_preference.days
    time_preference.days_except time_preference.end time_preference.price time_preference.start
    travel_kept.price unscheduled.base
    """.split()
)  # fmt: skip
# and its kinds of rule: one of another kind it leaves off, and says so
KINDS_OF_0_8_2 = frozenset(
    """
    after_event batch_by_day before_event break_days buffer chunk_cost close_to_due cluster daily_load deep_run
    elastic_shortfall energy even_load finish_early fit_gaps late_night late_tasks late_work meal_window
    minimize_changes open_value pacing pin_hold quota reserve runs_while_working same_course skippable sleep_min
    soft_late spread target_shortfall time_preference travel_kept unscheduled
    """.split()
)  # fmt: skip


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=3)


@pytest.mark.parametrize("text", ["no homework or math after 8pm", "groceries on sunday afternoons"])
def test_a_rule_of_a_newer_shape_holds_back_the_version_that_cant_read_it(app: App, text: str) -> None:
    app.do("rule_add", text="no work after 9pm")
    assert updates.has_newer_data(app.conn) is False
    before = {r["name"] for r in app.do("settings")["rules"]}
    app.do("rule_add", text=text)
    [name] = {r["name"] for r in app.do("settings")["rules"]} - before
    assert updates.has_newer_data(app.conn) is True
    app.do("rule_remove", name=name)
    assert updates.has_newer_data(app.conn) is False


def test_your_own_shortcuts_hold_it_back_too(app: App) -> None:
    app.do("settings_set", key="shortcuts", value={})
    assert updates.has_newer_data(app.conn) is True


def test_a_new_part_of_a_rule_is_one_that_holds_it_back() -> None:
    """Anything a rule can hold since: named in `updates.RULE_PARTS_SINCE`, or 0.8.2.0 would be offered over it."""
    here = {f"scope.{f.name}" for f in fields(Scope)} | {f"events.{f.name}" for f in fields(EventScope)}
    for kind, rule in RULE_TYPES.items():
        if rule.__module__.startswith("friday.") and kind in KINDS_OF_0_8_2:
            here |= {f"{kind}.{param}" for param in rule.Params.model_fields}
    since = {part.rpartition(".")[2] for part in here - OF_0_8_2}
    assert since == set(updates.RULE_PARTS_SINCE)


NEWER = [
    {"type": "time_preference", "name": "a", "reason": "No chemistry on odd weeks", "scope": {"weeks": "odd"},
     "params": {"start": "20:00", "end": "04:00"}},
    {"type": "time_preference", "name": "a", "reason": "No chemistry on odd weeks",
     "params": {"start": "20:00", "end": "04:00", "weeks": "odd"}},
    {"type": "late_cutoff", "name": "a", "reason": "No chemistry on odd weeks", "scope": {"weeks": "odd"},
     "params": {"day": "sun"}},
]  # fmt: skip


@pytest.mark.parametrize("newer", NEWER, ids=["scope", "params", "planner's own"])
def test_a_rule_this_version_cant_read_is_left_out_and_said(app: App, newer: dict[str, Any]) -> None:
    rules = app.do("settings")["rules"]
    app.do("settings_set", key="rules", value=[*rules, newer])
    app.do("add", text="essay due tue 5pm ~2h")
    assert replan(app.conn, app.now_utc)
    said = [n for n in app.do("status")["notices"] if "is off" in n]
    assert said == ["Rule No chemistry on odd weeks is off: this version of Friday can't read it"]
    assert any(b["title"] == "essay" for b in app.do("plan")["blocks"])
    app.do("triage")  # what tries other plans reads the same rules
    app.do("rule_set", name="a", enabled=False)  # switched off, there's nothing to say
    replan(app.conn, app.now_utc)
    assert not [n for n in app.do("status")["notices"] if "is off" in n]


@pytest.mark.parametrize("newer", NEWER[:2], ids=["scope", "params"])
def test_a_list_of_rules_given_to_try_is_still_refused(app: App, newer: dict[str, Any]) -> None:
    replan(app.conn, app.now_utc)
    with pytest.raises(FieldError, match="rules"):
        app.do("preview_weights", rules=[newer])
