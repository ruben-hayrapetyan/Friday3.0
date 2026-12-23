"""A rule's reading as you correct it, and what a rule reaches once it's saved (23 Dec, the audit). An emptied box or
a missing end made "Work between 10pm and None", a rule with no days, or no reading at all; a repeat or an event was
found only when it was typed exactly; a rule for two sorts of work was saved for all of it, and one about work took
lunch with it."""

import json
from pathlib import Path

import pytest

from friday.core.db import MIGRATIONS
from friday.core.items import FieldError
from friday.engine.problem import Problem
from friday.planner.build import build_problem
from friday.planner.contradictions import conflict
from friday.planner.prepare import build_input
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 October, 09:00


def corrected(app: App, text: str, **overrides: object) -> dict:
    return app.do("rule_read", text=text, overrides=json.dumps(overrides))


def mine(app: App) -> list[dict]:
    """Your rules as the planner has them."""
    return [r for r in app.do("settings")["rules"] if r["name"].startswith("you:")]


def problem(app: App) -> Problem:
    return build_problem(build_input(take_snapshot(app.conn, app.now_utc)))


def covered(app: App, name: str) -> set[str]:
    """The titles of the work a rule covers in the plan."""
    built = problem(app)
    (rule,) = [r for r in built.rules if r.name == name]
    return {i.title for i in built.items.values() if rule.applies(i)}


# Correcting a reading


@pytest.mark.parametrize("empty", [{"subject": ""}, {"subject": "  "}, {"at": ""}, {"at": None}, {"rel": None}])
def test_an_emptied_box_keeps_what_was_read(app: App, empty: dict) -> None:
    """The box you clear to type another word sent an empty one, and the reading vanished with the box."""
    assert corrected(app, "reading before 9am", **empty)["sentence"] == "Reading before 9am"
    app.do("rule_add", text="reading before 9am", overrides=empty)
    assert [r["reason"] for r in mine(app)] == ["Reading before 9am"]
    app.do("rule_edit", name=mine(app)[0]["name"], overrides=empty)
    assert [r["reason"] for r in mine(app)] == ["Reading before 9am"]


@pytest.mark.parametrize(
    ("text", "rel", "until", "said", "hours"),
    [
        ("no work after 10pm", "not_between", None, "No work between 10pm and 12am", ("22:00", "00:00")),
        ("no work after 10pm", "not_between", "", "No work between 10pm and 12am", ("22:00", "00:00")),
        ("reading before 9am", "between", None, "Reading between 9am and 11am", ("11:00", "09:00")),
        ("reading before 9am", "between", "10:30", "Reading between 9am and 10:30am", ("10:30", "09:00")),
    ],
)
def test_between_always_has_an_end(app: App, text: str, rel: str, until: str | None, said: str, hours: tuple) -> None:
    """ "Work between 10pm and None" was shown, saved, and kept out all hours up to 10pm."""
    change = {"rel": rel} | ({} if until is None else {"until": until})
    shown = corrected(app, text, **change)
    assert shown["sentence"] == said and shown["reading"]["until"]  # shown in its box, to change
    app.do("rule_add", text=text, overrides=change)
    (rule,) = mine(app)
    assert (rule["reason"], rule["params"]["start"], rule["params"]["end"]) == (said, *hours)


@pytest.mark.parametrize("wrong", [{"at": "25:00"}, {"at": "9"}, {"at": "noonish"}, {"rel": "beside"}])
def test_a_time_that_is_no_time_is_refused(app: App, wrong: dict) -> None:
    """Saved by a direct call, "Reading before " then broke the Rules page and every plan."""
    with pytest.raises(FieldError):
        app.do("rule_add", text="reading before 9am", overrides=wrong)
    app.do("rule_add", text="reading before 9am")
    with pytest.raises(FieldError):
        app.do("rule_edit", name=mine(app)[0]["name"], overrides=wrong)
    assert [r["reason"] for r in mine(app)] == ["Reading before 9am"]


@pytest.mark.parametrize("amount", [0, -1, "", None, "many"])
def test_a_limit_needs_its_hours(app: App, amount: object) -> None:
    if amount in ("", None):  # emptied: what was read stays
        assert corrected(app, "at most 4 hours a day", amount=amount)["sentence"] == "At most 4 h a day"
        return
    with pytest.raises(FieldError):
        app.do("rule_add", text="at most 4 hours a day", overrides={"amount": amount})
    assert mine(app) == []


@pytest.mark.parametrize("text", ["no work on sundays", "reading only on weekends"])
@pytest.mark.parametrize("days", [None, []])
def test_a_rule_about_days_needs_one(app: App, text: str, days: list | None) -> None:
    """ "Every day" made "No work ", which never applied, or "Reading only ", which barred reading for good."""
    shown = corrected(app, text, days=days)
    assert shown["reading"] is not None and shown["sentence"] == ""  # still there to correct
    assert shown["effect"] == "Pick at least one day"
    with pytest.raises(FieldError, match="[Pp]ick at least one day"):
        app.do("rule_add", text=text, overrides={"days": days})
    app.do("rule_add", text=text)
    before = mine(app)
    with pytest.raises(FieldError, match="[Pp]ick at least one day"):
        app.do("rule_edit", name=before[0]["name"], overrides={"days": days})
    assert mine(app) == before


def test_every_day_is_fine_for_a_rule_about_hours(app: App) -> None:
    assert corrected(app, "no work after 10pm on weekdays", days=None)["sentence"] == "No work after 10pm"


# Rewording one


def test_a_rule_reworded_into_one_you_have_is_refused(app: App) -> None:
    app.do("rule_add", text="no work after 10pm")
    app.do("rule_add", text="no work after 11pm")
    with pytest.raises(FieldError, match="Friday already has this rule: “No work after 10pm”"):
        app.do("rule_edit", name="you:no-work-after-11pm", text="no work after 10pm")
    assert [r["reason"] for r in mine(app)] == ["No work after 10pm", "No work after 11pm"]
    app.do("rule_edit", name="you:no-work-after-11pm", text="No work after 11pm", strength="Always")  # itself: fine


def test_a_rule_reworded_into_an_exam_focus_takes_the_one_you_have(app: App) -> None:
    """Both were on, 5 days and 2, and only the first counted."""
    app.do("rule_add", text="focus on exams 5 days before")
    app.do("rule_add", text="no work after 11pm")
    said = app.do("rule_read", text="focus on exams 2 days before", editing="you:no-work-after-11pm")
    assert "Focus on an exam's course 5 days before it" in said["replaces"]
    app.do("rule_edit", name="you:no-work-after-11pm", text="focus on exams 2 days before")
    assert [(r["name"], r["reason"]) for r in mine(app)] == [
        ("you:exam-focus", "Focus on an exam's course 2 days before it")
    ]


# What a rule finds


@pytest.mark.parametrize("title", ["Dishes", "Do the dishes", "dish"])
@pytest.mark.parametrize("words", ["dishes", "Dishes", "dish"])
def test_a_repeat_is_found_by_its_words_one_or_many(app: App, title: str, words: str) -> None:
    """ "Dishes at least 2 days apart" was refused with a repeating Dishes there: its s was cut off the words alone."""
    app.do("series_add", title=title, every="day", duration_min=30)
    assert f"Sets it on {title}" in app.do("rule_read", text=f"{words} at least 2 days apart")["effect"]
    app.do("rule_add", text=f"{words} at least 2 days apart")


def test_a_repeat_of_another_name_is_not_found(app: App) -> None:
    app.do("series_add", title="Dishwasher", every="day", duration_min=30)
    with pytest.raises(FieldError, match="no repeating task"):
        app.do("rule_add", text="dishes at least 2 days apart")


def test_right_after_an_event_finds_it_by_its_words(app: App) -> None:
    """ "Shower right after soccer" did nothing when the event was called "Soccer practice", and nothing said so."""
    app.do("add", title="Soccer practice", start="2026-10-20T14:00", end="2026-10-20T15:00")
    assert app.do("rule_read", text="shower right after soccer")["effect"].endswith(". Matches Soccer practice")
    app.do("rule_add", text="shower right after soccer")
    app.do("add", title="Shower", duration_min=30, due="2026-10-20T23:00")
    built = problem(app)
    (rule,) = [r for r in built.rules if r.name.startswith("you:")]
    assert rule.ends  # it has that day's end to go by


def test_right_after_an_event_you_dont_have_says_so(app: App) -> None:
    effect = app.do("rule_read", text="shower right after soccer")["effect"]
    assert effect.endswith("No event has those words in its title yet")


def test_right_after_class_names_your_classes(app: App) -> None:
    app.do("add", title="CS 3110 Lecture", preset="Class", start="2026-10-20T14:00", end="2026-10-20T15:15")
    assert app.do("rule_read", text="gym right after class")["effect"].endswith(". Matches CS 3110 Lecture")


# What a rule covers


def test_a_rule_for_two_sorts_of_work_covers_those_two(app: App) -> None:
    """ "No homework or math after 9pm" covered everything."""
    app.do("area_add", name="Math")
    app.do("add", title="Homework 5", preset="Assignment", duration_min=60, due="2026-10-22T23:00")
    app.do("add", title="Series notes", preset="Reading", area="Math", duration_min=60, due="2026-10-22T23:00")
    app.do("add", title="Clean the garage", preset="Chore", duration_min=60, due="2026-10-22T23:00")
    app.do("rule_add", text="no homework or math after 9pm", strength="Always")
    assert covered(app, mine(app)[0]["name"]) == {"Homework 5", "Series notes"}


def test_a_rule_follows_a_tag_it_names_to_its_new_name(app: App) -> None:
    """A rule in your words stopped reaching a renamed tag's work: only the built-in ways of naming one followed it."""
    math = app.do("area_add", name="Math")["id"]
    app.do("add", title="Series notes", preset="Reading", area="Math", duration_min=60, due="2026-10-22T23:00")
    app.do("rule_add", text="no math on fridays")
    app.do("rule_add", text="no chores or math after 9pm")
    app.do("area_edit", id=math, name="Algebra")
    assert [r["reason"] for r in mine(app)] == ["No Algebra on Fri", "Chores or Algebra before 9pm"]
    assert all(covered(app, r["name"]) == {"Series notes"} for r in mine(app))
    app.do("rule_set", name=mine(app)[0]["name"], strength="Strongly")  # read anew from what was kept
    assert mine(app)[0]["reason"] == "No Algebra on Fri" and covered(app, mine(app)[0]["name"]) == {"Series notes"}


def test_a_kind_one_of_two_names_cant_be_deleted_under_the_rule(app: App) -> None:
    app.do("area_add", name="Math")
    app.do("rule_add", text="no chores or math after 9pm")
    with pytest.raises(FieldError, match="is about Chore"):
        app.do("kind_remove", name="Chore", move_to="Errand")


def meals(app: App) -> None:
    for title, opens, closes in (("Lunch", 450, 630), ("Dinner", 780, 990)):
        app.do("series_add", title=title, preset="Routine", every="day", release_offset_min=opens,
               due_offset_min=closes, duration_min=45)  # fmt: skip


@pytest.mark.parametrize(
    "text", ["no work on saturdays", "no work after 6pm", "keep saturdays free", "at most 4 hours of work a day"]
)
def test_meals_keep_their_time_under_a_rule_about_work(app: App, text: str) -> None:
    """ "No work on Saturdays" at Always left that day without lunch and dinner."""
    meals(app)
    app.do("add", title="Essay", preset="Assignment", duration_min=120, due="2026-10-25T23:00")

    def meal_room() -> dict[str, set[int]]:  # the meals of the days planned, by the times each may start
        items = problem(app).items.items()
        return {k: set(i.allowed_set) for k, i in items if i.preset == "Routine" and i.allowed_set}

    room = meal_room()
    assert len(room) >= 12
    app.do("rule_add", text=text, strength="Always")
    assert meal_room() == room
    assert covered(app, mine(app)[0]["name"]) == {"Essay"}


def test_rules_about_work_saved_before_leave_meals_alone_too(app: App) -> None:
    for text in ("no work on saturdays", "at most 4 hours of work a day", "keep fridays free", "reading before 9am",
                 "finish things 2 days early", "work right after class", "gym is optional",
                 "no work after 10pm the night before climbing club"):  # fmt: skip
        app.do("rule_add", text=text)
    now = app.do("settings")["rules"]
    old = [r | {"scope": None} if r["scope"] == {"except_preset": ["Routine"]} and r in mine(app) else r for r in now]
    old.append({"type": "time_preference", "name": "own", "scope": None, "params": {"days": ["sun"], "price": 1.0}})
    app.conn.execute("UPDATE settings SET value = ? WHERE key = 'rules'", [json.dumps(old)])
    (path,) = MIGRATIONS.glob("*_rules_about_work.sql")
    app.conn.executescript(path.read_text())
    after = app.do("settings")["rules"]
    assert [r for r in after if r["name"] != "own"] == now  # each as it's made now, in its order
    assert next(r for r in after if r["name"] == "own")["scope"] is None  # not one you said in words: as it was


def test_rules_saved_before_follow_your_classes_and_keep_to_their_day(app: App) -> None:
    """Rules made before were saved as they were misread: "right after class" after events called "class", and
    "groceries on sunday afternoons" with nothing against Monday."""
    for text in ("gym right after class", "work right after class", "shower right after soccer",
                 "groceries on sunday afternoons", "deep work in the mornings on weekdays",
                 "no reading between 5pm and 7pm on weekdays"):  # fmt: skip
        app.do("rule_add", text=text)
    now = app.do("settings")["rules"]
    old = json.loads(json.dumps(now))
    for r in old:
        if (r["params"].get("events") or {}).get("event_kind") == "class":
            r["params"]["events"] = {"title": "class"}
        r["params"].pop("other_days", None)
    assert old != now
    app.conn.execute("UPDATE settings SET value = ? WHERE key = 'rules'", [json.dumps(old)])
    (path,) = MIGRATIONS.glob("*_rules_about_work.sql")
    app.conn.executescript(path.read_text())
    assert app.do("settings")["rules"] == now


def test_the_built_in_daily_limit_typed_again_is_the_same_rule(app: App) -> None:
    """Both leave meals alone now, so "at most 8 hours a day" is the rule Friday comes with, not a second one."""
    with pytest.raises(FieldError, match="already has this rule: “At most 8 h of work a day”"):
        app.do("rule_add", text="at most 8 hours a day")
    app.do("rule_add", text="at most 7 hours a day")
    assert [r["params"] for r in mine(app)] == [{"threshold": "7h"}]


def test_a_rule_about_work_never_says_it_covers_nothing(app: App) -> None:
    app.do("rule_add", text="no work after 11pm")
    app.do("add", title="Dentist", start="2026-10-20T14:00", end="2026-10-20T15:00")
    replan(app.conn, app.now_utc)
    (rule,) = [r for r in app.do("rules") if r["source"] == "you"]
    assert rule["effect"] != "Covers nothing in this plan"


def test_one_thing_given_a_day_and_hours_is_kept_to_that_day(app: App) -> None:
    """ "Groceries on sunday afternoons" at Always: Friday put them on Monday at 9am and called the rule kept."""
    app.do("add", title="Groceries", duration_min=60, due="2026-10-25T23:00")
    app.do("rule_add", text="groceries on sunday afternoons", strength="Always")
    built = problem(app)
    (item,) = [i for i in built.items.values() if i.title == "Groceries"]
    slots = [built.grid.slots[s] for s in item.allowed_set]
    assert slots and {s.weekday for s in slots} == {6}
    assert min(s.local_minute for s in slots) == 12 * 60 and max(s.local_minute for s in slots) < 17 * 60


def test_a_night_that_ends_late_leaves_the_day_open(app: App) -> None:
    def hours() -> tuple[str, str]:
        (rule,) = mine(app)
        return rule["params"]["start"], rule["params"]["end"]

    app.do("rule_add", text="never work after 4:30am", strength="Always")
    assert hours() == ("04:30", "07:30")  # until you wake
    app.do("settings_set", key="sleep", value={"mon": {"bedtime": "23:00", "wake": "10:00"}})  # one night: as it was
    assert hours() == ("04:30", "07:30")
    days = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
    app.do("settings_set", key="sleep", value={d: {"bedtime": "02:00", "wake": "10:00"} for d in days})
    assert hours() == ("04:30", "10:00")  # and it follows your nights
    app.do("rule_set", name=mine(app)[0]["name"], strength="Prefer")
    assert hours() == ("04:30", "10:00")


# Telling rules apart


def rule(name: str, scope: dict | None, **params: object) -> dict:
    return {"type": "time_preference", "name": name, "scope": scope, "params": {"price": "forbid", **params}}


EITHER = {"any_of": [{"preset": "Assignment"}, {"subject": ["Math"]}]}


def test_two_rules_for_the_same_pair_are_compared_whatever_order_it_was_said_in() -> None:
    morning = rule("a", EITHER, start="12:00", end="08:00")
    turned = rule("b", {"any_of": EITHER["any_of"][::-1]}, start="08:00", end="12:00")
    found = conflict(morning, turned)
    assert found and "leave no time for assignment or math" in found.why


def test_a_pair_is_not_all_work_nor_another_pair() -> None:
    morning = rule("a", EITHER, start="12:00", end="08:00")
    other = rule("b", {"any_of": [{"preset": "Reading"}, {"subject": ["Math"]}]}, start="08:00", end="12:00")
    assert conflict(morning, other) is None
    everything = rule("c", {"except_preset": ["Routine"]}, start="08:00", end="12:00")
    found = conflict(everything, morning)
    assert found and "assignment or math" in found.why


def test_a_thing_kept_to_one_afternoon_has_no_time_when_that_afternoon_is_free_of_it() -> None:
    sundays = rule("a", {"title": "groceries"}, start="17:00", end="12:00", days=["sun"], other_days=True)
    never = rule("b", {"title": "groceries"}, start="12:00", end="17:00", days=["sun"])
    whole_day = rule("c", {"title": "groceries"}, days=["sun"])
    for other in (never, whole_day):  # Sunday is named either way: the other days weren't asked about
        for found in (conflict(other, sundays), conflict(sundays, other)):
            assert found and found.why == "together they leave no time for groceries on Sundays"
            assert found.days == ("sun",)
