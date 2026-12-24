"""Settings and paces through the registry (DESIGN §17): a pace setting changed in part, switching pace for some
days or until a date, the refusals in words, deleting a pace your week uses, and a day override's checks."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from friday.core.items import FieldError
from friday.planner.store import load_settings
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def test_a_weekly_pace_keeps_the_default_pace(app: App) -> None:
    app.do("settings_set", key="pace", value={"weekly": {"sat": "Easy"}})
    pace = app.do("settings")["pace"]
    assert pace["default"] == "Normal" and pace["weekly"] == {"sat": "Easy"}


def test_a_pace_until_a_day_said_in_words_ends_that_day(app: App) -> None:
    out = app.do("pace", name="easy", until="friday")
    assert out["end_date"] == "2026-10-23"
    assert out["message"] == "Easy pace, today through Fri, Oct 23. Then back to Normal."


def test_switching_back_to_the_default_pace_says_just_that(app: App) -> None:
    app.do("pace", name="easy")
    assert app.do("pace", name="normal")["message"] == "Normal pace from today."


@pytest.mark.parametrize(
    ("given", "field", "said"),
    [
        ({"name": "easy", "for_days": 0}, "for_days", "must be at least 1"),
        ({"name": "easy", "until": "whenever"}, "until", "'whenever' isn't a date"),
        ({"name": "nope"}, "name", "no pace called nope; saved: Normal, Easy, Push"),
        ({"capacity": 5}, "dials", "less than or equal to 1.5"),
    ],
)
def test_a_pace_that_cannot_be_set_says_why(app: App, given: dict, field: str, said: str) -> None:
    with pytest.raises(FieldError, match=said) as refused:
        app.do("pace", **given)
    assert refused.value.field == field
    assert app.table("pace_periods") == []


def test_a_saved_pace_with_a_dial_out_of_range_is_refused(app: App) -> None:
    with pytest.raises(FieldError, match="greater than or equal to 0.3") as refused:
        app.do("pace_save", name="Gentle", capacity=-3)
    assert refused.value.field == "dials" and "Gentle" not in app.do("settings")["paces"]


def test_deleting_a_pace_that_does_not_exist_is_refused(app: App) -> None:
    with pytest.raises(FieldError, match="no pace called nope"):
        app.do("pace_delete", name="nope")


def test_deleting_a_pace_your_week_uses_puts_those_days_back_to_the_default(app: App) -> None:
    app.do("settings_set", key="pace", value={"weekly": {"sat": "Easy", "sun": "Push"}})
    assert app.do("pace_delete", name="easy")["message"] == "Deleted pace Easy"
    settings = app.do("settings")
    assert settings["pace"]["weekly"] == {"sun": "Push"} and "Easy" not in settings["paces"]


def test_a_day_override_with_a_time_that_does_not_exist_is_refused(app: App) -> None:
    with pytest.raises(FieldError, match="'25:00' is not a time like 04:00") as refused:
        app.do("day_override", date="2026-10-21", bedtime="25:00")
    assert refused.value.field == "bedtime"  # said on the time, not the date
    with pytest.raises(ValidationError, match="margin_min"):
        app.do("day_override", date="2026-10-21", margin_min=-5)
    assert app.table("day_overrides") == []


def test_a_night_that_is_not_its_own_times_is_refused_in_words(app: App) -> None:
    with pytest.raises(FieldError, match="mon: give its times") as refused:
        app.do("settings_set", key="sleep", value={"mon": "bad"})
    assert refused.value.field == "value"


def test_a_category_or_filter_whose_pattern_cant_be_read_is_refused_by_name(app: App) -> None:
    """23 Dec, the audit: the page judged the patterns by its own browser's reading, which on macOS 14 can't read the
    ones Friday came with; Friday reads them, so it says which can't be."""
    now = app.do("settings")["categories"]
    travel = now["categories"][1] | {"pattern": "flight("}
    with pytest.raises(FieldError, match="categories: the pattern of Travel can't be read") as refused:
        app.do("settings_set", key="categories", value=now | {"categories": [now["categories"][0], travel]})
    assert refused.value.field == "value"
    with pytest.raises(FieldError, match="categories: the pattern of the filter can't be read"):
        app.do("settings_set", key="categories", value=now | {"filter": {"label": "Hours", "pattern": "["}})
    # the ones it came with, and one of yours only Python reads, are saved
    mine = now["categories"][1] | {"pattern": r"(?-i:TRIP)|(?P<way>flight|train)"}
    app.do("settings_set", key="categories", value=now | {"categories": [now["categories"][0], mine]})
    assert app.do("settings")["categories"]["categories"][1]["pattern"] == mine["pattern"]


def test_a_broken_pattern_kept_from_before_stops_nothing(app: App) -> None:
    kept = app.do("settings")["categories"]
    kept["categories"][1]["pattern"] = "flight("
    app.do("settings_set", key="categories", value=app.do("settings")["categories"])
    app.conn.execute("UPDATE settings SET value = ? WHERE key = 'categories'", [json.dumps(kept)])
    app.conn.commit()
    assert app.do("settings")["categories"]["categories"][1]["pattern"] == "flight("  # every page still opens
    assert app.do("add", text="essay 2h due fri")["item"]["id"]


def test_a_setting_from_another_version_is_passed_over_not_a_friday_that_wont_start(
    app: App, caplog: pytest.LogCaptureFixture
) -> None:
    """23 Dec, the audit: going from a test version back to everyone's, a setting it didn't know stopped Friday while
    starting, every time. The rest are read, and what's passed over stays in the data."""
    put = "INSERT INTO settings (user_id, key, value, version, updated_utc) VALUES (1, ?, ?, 99, '2026-10-19T13:00Z')"
    app.conn.execute(put, ["teleport", '{"to": "the moon"}'])
    app.conn.execute("DELETE FROM settings WHERE key IN ('gmail', 'paces')")
    app.conn.execute(put, ["gmail", '{"enabled": true, "shade": "blue"}'])
    app.conn.execute(put, ["paces", '{"Easy": {"capacity": 0.6, "rest": 1.0, "spread": 1.0, "growth": 1.0, "odd": 3}}'])
    now = load_settings(app.conn)
    assert "teleport" not in now and now["gmail"].enabled is True and now["paces"]["Easy"].capacity == 0.6
    assert app.do("settings")["time"]["timezone"]  # Friday goes on
    assert "teleport" in caplog.text and "shade" in caplog.text
    assert [s["value"] for s in app.table("settings") if s["key"] == "teleport"] == ['{"to": "the moon"}']


def test_a_setting_you_change_is_still_checked(app: App) -> None:
    with pytest.raises(Exception, match="no such settings key"):
        app.do("settings_set", key="teleport", value=1)
    with pytest.raises(Exception, match="shade"):
        app.do("settings_set", key="gmail", value={"shade": "blue"})


def test_deleting_a_pace_some_days_use_replans_them() -> None:
    """23 Dec, the audit: Saturdays went back to the default pace in Settings and kept the old one's times."""
    from friday.commands.all import REGISTRY

    assert REGISTRY["pace_delete"].affects_plan is True


# 24 Dec, the audit: a saved pace changed while you're on it changed nothing (a period keeps its own copy of the
# dials), and your pace then read "Custom"; the usual pace, changed the same way, took effect at once.


def test_a_pace_changed_while_youre_on_it_takes_effect(app: App) -> None:
    app.do("pace", name="Easy")
    app.do("pace", name="Push", start="2026-10-26", for_days=7)
    app.do("pace_save", name="Easy", capacity=0.9)
    now = app.do("paces")
    assert (now["now_label"], now["now_dials"]["capacity"]) == ("Easy", 0.9)
    held = [k["value"] for k in app.table("kv") if k["key"] == "next_stability"]
    assert [float(v) for v in held] == [app.do("settings")["pace"]["switch_stability"]]  # as switching to it does
    app.do("undo", command_id=app.results[-3].command_id)
    now = app.do("paces")
    assert (now["now_label"], now["now_dials"]["capacity"]) == ("Easy", 0.6)


def test_a_pace_changed_reaches_the_days_to_come_and_leaves_the_days_gone(app: App) -> None:
    app.do("pace", name="Easy", for_days=2)  # Monday and Tuesday
    app.at("2026-10-22T09:00")
    app.do("pace", name="Easy", start="2026-10-26", for_days=7)
    app.do("pace_save", name="easy", capacity=0.9)
    kept = {p["start_date"]: json.loads(p["dials"])["capacity"] for p in app.table("pace_periods")}
    assert kept == {"2026-10-19": 0.6, "2026-10-26": 0.9}


def test_dials_you_set_by_hand_arent_changed_with_a_pace(app: App) -> None:
    app.do("pace", growth=0.5)  # from Normal's
    app.do("pace_save", name="Easy", capacity=0.9)
    now = app.do("paces")
    assert (now["now_label"], now["now_dials"]["growth"], now["now_dials"]["capacity"]) == ("Custom", 0.5, 1.0)
