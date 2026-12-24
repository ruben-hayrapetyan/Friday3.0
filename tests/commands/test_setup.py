"""Setup: the questions Friday asks when it first opens. They start from what Friday does now, and each answer sets
what it's about, in one change you can undo."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from friday.commands.fetching import sync
from friday.commands.setup import tuned
from friday.core.settings import REFERENCE_RULES
from friday.planner.snapshot import take_snapshot
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import SINCE, UNTIL, calendar, mac_event


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # weekdays 07:30 to 23:30, weekends 09:00 to 00:30


def answers(app: App, **change: Any) -> dict[str, Any]:
    return app.do("setup")["answers"] | change


def settings(app: App) -> dict[str, Any]:
    return take_snapshot(app.conn, app.now_utc).settings


def rule(app: App, name: str) -> Any:
    return next(r for r in settings(app)["rules"] if r.name == name)


def test_the_questions_start_from_what_friday_does_now(app: App) -> None:
    out = app.do("setup")
    assert out["done"] is False
    assert out["answers"] == {
        "wake": "07:30",
        "bedtime": "23:30",
        "weekend_wake": "09:00",
        "weekend_bedtime": "23:30",  # Friday night is a weekday's in the test week
        "normal_hours": 8.0,
        "most_hours": 10.0,
        "focus_hours": 3.0,
        "evening_free": 2.0,
        "evening_from": "18:00",
        "weekend_free": 4.0,
        "finish_early_days": 1,
        "brief": True,
        "school": True,  # a student unless Setup hears otherwise (C97)
        "calendars": [],
    }


def test_answers_set_sleep_load_focus_free_time_and_the_brief(app: App) -> None:
    app.do(
        "setup_save",
        **answers(
            app,
            wake="08:00",
            bedtime="00:30",
            weekend_wake="10:30",
            weekend_bedtime="02:00",
            normal_hours=5,
            most_hours=7.5,
            focus_hours=1.5,
            evening_free=3,
            evening_from="19:00",
            weekend_free=6,
            finish_early_days=2,
            brief=False,
        ),
    )
    s = settings(app)
    assert {d: (s["sleep"][d].wake, s["sleep"][d].bedtime) for d in ("mon", "thu", "fri", "sat", "sun")} == {
        "mon": ("08:00", "00:30"),
        "thu": ("08:00", "00:30"),
        "fri": ("08:00", "02:00"),  # Friday night is the weekend's, Friday morning isn't
        "sat": ("10:30", "02:00"),
        "sun": ("10:30", "00:30"),
    }
    assert s["sleep"]["mon"].margin_min == 60  # what wasn't asked stays
    assert set(s["daily_cap"].values()) == {7.5}
    assert rule(app, "daily_load").params["threshold"] == "5h"
    assert rule(app, "deep_run").params["threshold"] == "1.5h"
    evenings = rule(app, "weekday_evenings").params
    assert (evenings["start"], evenings["end"], evenings["free"]) == ("19:00", "23:00", "3h")
    assert rule(app, "weekends").params["free"] == "6h"
    assert rule(app, "finish_early").params["days"] == 2
    assert s["notify"].morning_brief is False
    out = app.do("setup")
    assert out["done"] is True
    assert out["answers"]["focus_hours"] == 1.5 and out["answers"]["weekend_bedtime"] == "02:00"


def test_none_of_it_switches_a_rule_off_and_some_switches_it_back_on(app: App) -> None:
    app.do("setup_save", **answers(app, evening_free=0, weekend_free=0, finish_early_days=0))
    assert not rule(app, "weekday_evenings").enabled and not rule(app, "weekends").enabled
    assert not rule(app, "finish_early").enabled
    assert rule(app, "weekday_evenings").params["free"] == "2h"  # kept for when it's back
    assert answers(app)["evening_free"] == 0 and answers(app)["finish_early_days"] == 0
    app.do("setup_save", **answers(app, evening_free=1, finish_early_days=1))
    assert rule(app, "weekday_evenings").enabled and rule(app, "weekday_evenings").params["free"] == "1h"
    assert rule(app, "finish_early").enabled and not rule(app, "weekends").enabled


def test_a_heavy_day_is_never_less_than_a_normal_one(app: App) -> None:
    app.do("setup_save", **answers(app, normal_hours=9, most_hours=6))
    assert set(settings(app)["daily_cap"].values()) == {9}


def test_your_calendars_shown_or_hidden_and_counted_or_not(app: App) -> None:
    home, rooms, work = calendar("home", "Home"), calendar("rooms", "Library Rooms"), calendar("work", "Work")
    app.do(
        "mac_sync",
        calendars=[home, rooms, work],
        events=[
            mac_event("a", "home", "Dentist", "2026-10-20T10:00", "2026-10-20T11:00"),
            mac_event("b", "home", "Haircut", "2026-10-21T10:00", "2026-10-21T11:00"),
            mac_event("c", "rooms", "Room 3", "2026-10-22T10:00", "2026-10-22T11:00"),
            mac_event("d", "home", "Next month", "2026-11-20T10:00", "2026-11-20T11:00"),  # past two weeks
        ],
        since=SINCE,
        until=UNTIL,
    )
    sync(app.conn, app.now_utc)
    out = app.do("setup")
    assert out["events"] == {"Home": 2, "Library Rooms": 1}
    assert out["answers"]["calendars"] == [  # most events first; room bookings start out not counted
        {"name": "Home", "shown": True, "busy": True},
        {"name": "Library Rooms", "shown": True, "busy": False},
        {"name": "Work", "shown": True, "busy": True},
    ]
    app.do("settings_set", key="calendar_look", value={"toolbar": ["Old feed"]})
    picked = [
        {"name": "Home", "shown": False, "busy": False},
        {"name": "Library Rooms", "shown": False, "busy": False},
        {"name": "Work", "shown": True, "busy": True},
    ]
    app.do("setup_save", **answers(app, calendars=picked))
    s = settings(app)
    assert list(s["calendar_look"].toolbar) == ["Old feed", "Home", "Library Rooms"]  # one not asked about stays
    assert s["busy"].calendars == {"Home": False, "Library Rooms": False, "Work": True}
    assert answers(app)["calendars"] == picked
    app.do("setup_save", **answers(app, calendars=[{"name": "Home", "shown": True, "busy": True}]))
    assert list(settings(app)["calendar_look"].toolbar) == ["Old feed", "Library Rooms"]


def test_one_undo_takes_back_every_answer(app: App) -> None:
    before = settings(app)
    said = app.full("setup_save", payload=answers(app, wake="06:00", focus_hours=1, brief=False), provisional=False)
    app.do("undo", command_id=said.command_id)
    after = settings(app)
    assert after["sleep"] == before["sleep"] and after["rules"] == before["rules"]
    assert after["notify"] == before["notify"] and after["daily_cap"] == before["daily_cap"]
    assert app.do("setup")["done"] is False


def test_a_removed_built_in_rule_comes_back_when_an_answer_needs_it() -> None:
    without = [r for r in REFERENCE_RULES if r.name != "weekends"]
    assert tuned(without, "weekends", {"free": "0h"}, enabled=False) == without
    back = next(r for r in tuned(without, "weekends", {"free": "3h"}) if r.name == "weekends")
    assert back.enabled and back.params["free"] == "3h" and back.params["start"] == "10:00"


def test_answers_out_of_range_are_refused(app: App) -> None:
    with pytest.raises(ValidationError):
        app.do("setup_save", **answers(app, normal_hours=0))
    with pytest.raises(ValidationError):
        app.do("setup_save", **answers(app, wake="7am"))
    assert app.do("setup")["done"] is False


def test_any_amount_you_type_is_kept_as_typed(app: App) -> None:
    app.do("setup_save", **answers(app, normal_hours=6.25, most_hours=11, focus_hours=0.75, evening_free=4.5))
    assert rule(app, "daily_load").params["threshold"] == "6.25h"
    assert rule(app, "deep_run").params["threshold"] == "0.75h"
    out = answers(app)
    assert (out["normal_hours"], out["most_hours"], out["focus_hours"], out["evening_free"]) == (6.25, 11, 0.75, 4.5)


def test_a_notifications_setting_saved_before_they_were_removed_still_loads_with_its_brief_switch() -> None:
    """27 Oct: notifications were removed; what you had saved (channels, quiet hours, kinds) is dropped on reading."""
    from friday.core.settings import validate_value

    old = {"channels": [], "quiet": None, "max_per_day": 8, "app_url": "https://me.ts.net",
           "types": {"morning_brief": False, "evening_review": True}}  # fmt: skip
    kept = validate_value("notify", old)
    assert (kept.morning_brief, kept.app_url) == (False, "https://me.ts.net")
    assert validate_value("notify", {}).morning_brief is True


def test_the_tour_is_offered_once_and_remembered_by_friday_not_the_window(app: App) -> None:
    # 31 Oct: "make sure that when the initialization screen gets merged into the main, that it doesn't run every time"
    assert app.do("setup")["toured"] is False
    app.do("tour_offered")
    assert app.do("setup")["toured"] is True


def test_going_through_again_changes_only_what_you_change(app: App) -> None:
    # The audit (31 Oct): an answer left as it was still wrote Monday's sleep and cap over every day and switched a
    # rule you'd turned off back on.
    sleep = app.do("settings")["sleep"]
    sleep["tue"] = {**sleep["tue"], "wake": "06:30"}
    app.do("settings_set", key="sleep", value=sleep)
    app.do("settings_set", key="daily_cap", value=app.do("settings")["daily_cap"] | {"sat": 4})
    app.do("rule_set", name="deep_run", enabled=False)
    app.do("setup_save", **answers(app))  # through again, nothing changed
    assert settings(app)["sleep"]["tue"].wake == "06:30"
    assert settings(app)["daily_cap"]["sat"] == 4
    assert not rule(app, "deep_run").enabled
    app.do("setup_save", **answers(app, wake="08:00"))  # the wake time changed: only that
    assert settings(app)["sleep"]["tue"].wake == "08:00" and settings(app)["sleep"]["sat"].wake != "08:00"
    assert settings(app)["daily_cap"]["sat"] == 4 and not rule(app, "deep_run").enabled


def test_saying_you_are_not_in_school_is_kept(app: App) -> None:
    assert settings(app)["school"] is True
    app.do("setup_save", **answers(app, school=False))
    assert settings(app)["school"] is False and app.do("setup")["answers"]["school"] is False


# 23 Dec, the audit: changing one answer changed, or was refused for, what it isn't about


def caps(app: App) -> dict[str, float]:
    return dict(settings(app)["daily_cap"])


OWN = dict.fromkeys(("mon", "tue", "wed", "thu", "fri"), 10.0) | {"sat": 3.0, "sun": 0.0}


def test_a_normal_day_changed_leaves_each_days_own_limit(app: App) -> None:
    """Every day became Monday's 10 hours, so weekends filled with work."""
    app.do("settings_set", key="daily_cap", value=OWN)
    app.do("setup_save", **answers(app, normal_hours=7))
    assert caps(app) == OWN and rule(app, "daily_load").params["threshold"] == "7h"


def test_a_heavy_day_changed_leaves_the_days_you_keep_lighter(app: App) -> None:
    app.do("settings_set", key="daily_cap", value=OWN)
    app.do("setup_save", **answers(app, most_hours=12))
    assert caps(app) == OWN | dict.fromkeys(("mon", "tue", "wed", "thu", "fri"), 12.0)
    app.do("setup_save", **answers(app, most_hours=2, normal_hours=2))  # "at most" holds for every day
    assert caps(app) == dict.fromkeys(OWN, 2.0) | {"sun": 0.0}


def test_the_heavy_day_asked_about_is_your_heaviest(app: App) -> None:
    """With Monday off, the question showed 0 hours, and any change to a normal day made every limit its hours."""
    app.do("settings_set", key="daily_cap", value=OWN | {"mon": 0})
    assert answers(app)["most_hours"] == 10
    app.do("setup_save", **answers(app, normal_hours=7))
    assert caps(app) == OWN | {"mon": 0}


def test_a_normal_day_past_the_heaviest_raises_it(app: App) -> None:
    app.do("settings_set", key="daily_cap", value=OWN)
    app.do("setup_save", **answers(app, normal_hours=11))
    assert caps(app) == OWN | dict.fromkeys(("mon", "tue", "wed", "thu", "fri"), 11.0)


@pytest.mark.parametrize(
    ("name", "number", "answer", "shown"),
    [("deep_run", 10, "focus_hours", 10), ("finish_early", 14, "finish_early_days", 14),
     ("weekday_evenings", 7, "evening_free", 7), ("weekends", 12, "weekend_free", 12),
     ("daily_load", 16, "normal_hours", 10)],  # no more than the heaviest day's (24 Dec)
)  # fmt: skip
def test_a_rule_set_further_than_setups_own_choices_stops_no_other_answer(
    app: App, name: str, number: float, answer: str, shown: float
) -> None:
    """Changing only the wake time was refused with "focus_hours: Input should be less than or equal to 8"."""
    app.do("rule_edit", name=name, number=number)
    assert answers(app)[answer] == shown
    before = settings(app)["rules"]
    app.do("setup_save", **answers(app, wake="08:00"))
    assert settings(app)["sleep"]["mon"].wake == "08:00" and settings(app)["rules"] == before


@pytest.mark.parametrize("load_rule", [True, False])
def test_no_work_at_all_stops_no_other_answer(app: App, load_rule: bool) -> None:
    app.do("settings_set", key="daily_cap", value=dict.fromkeys(OWN, 0))
    app.do("rule_set", name="daily_load", enabled=load_rule)
    app.do("setup_save", **answers(app, brief=False))
    assert set(caps(app).values()) == {0} and settings(app)["notify"].morning_brief is False
    assert rule(app, "daily_load").enabled is load_rule


def test_a_short_stretch_typed_as_a_rule_stops_no_other_answer(app: App) -> None:
    rules = [r.model_dump() for r in settings(app)["rules"]]
    for r in rules:
        if r["name"] == "deep_run":
            r["params"] = r["params"] | {"threshold": "25m"}
    app.do("settings_set", key="rules", value=rules)
    app.do("setup_save", **answers(app, brief=False))
    assert rule(app, "deep_run").params["threshold"] == "25m"


# 24 Dec, the second audit


def test_a_normal_day_is_never_shown_longer_than_your_heaviest(app: App) -> None:
    """With days of at most 6 hours, Setup opened on "8 h, up to 6 h", and passing its Work step made every day 8."""
    app.do("settings_set", key="daily_cap", value=dict.fromkeys(OWN, 6))
    shown = answers(app)
    assert (shown["normal_hours"], shown["most_hours"]) == (6, 6)
    app.do("setup_save", **answers(app, wake="08:00", most_hours=max(shown["most_hours"], shown["normal_hours"])))
    assert set(caps(app).values()) == {6} and rule(app, "daily_load").params["threshold"] == "8h"
    app.do("setup_save", **answers(app, most_hours=9))
    assert answers(app)["normal_hours"] == 8, "the rule's own 8 hours, again within the limit"


def test_new_nights_move_the_rules_that_run_up_to_them(app: App) -> None:
    """As the same change in Settings: a rule kept until you wake stayed at the old hour, so mornings had no work."""
    nights = dict.fromkeys(OWN, {"bedtime": "05:00", "wake": "13:00", "margin_min": 60})
    app.do("settings_set", key="sleep", value=nights)
    before = {r.name for r in settings(app)["rules"]}
    app.do("rule_add", text="never work after 4:30am")
    [name] = {r.name for r in settings(app)["rules"]} - before
    assert rule(app, name).params["end"] == "13:00"
    new = {"bedtime": "23:30", "wake": "07:30", "weekend_bedtime": "23:30", "weekend_wake": "07:30"}
    app.do("setup_save", **answers(app, **new, focus_hours=2))
    assert rule(app, name).params["end"] == "07:30" and rule(app, "deep_run").params["threshold"] == "2h"


@pytest.mark.parametrize("days", [1.5, 2])
def test_finishing_early_by_part_of_a_day_stops_no_other_answer(app: App, days: float) -> None:
    """Rules' pencil takes 1.5 days, and after it no answer of Setup's could be saved."""
    app.do("rule_edit", name="finish_early", number=days)
    assert answers(app)["finish_early_days"] == days
    app.do("setup_save", **answers(app, wake="08:00"))
    assert settings(app)["sleep"]["mon"].wake == "08:00" and rule(app, "finish_early").params["days"] == days
