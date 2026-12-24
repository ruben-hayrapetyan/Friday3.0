"""What Friday's lengths learn from (DESIGN §6.6; the rule itself: tests/estimate, tests/commands/test_friday_decides)
and the learned energy map (§21.7), through the registry."""

from pathlib import Path

import pytest

from friday.commands.learned import keep, learn_nightly
from friday.core.db import connect
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from friday.planner.store import kv_get, kv_set
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, now="2026-10-01T09:00", horizon_days=3)
    app.do("area_add", name="CS")
    return app


def finish(app: App, title: str, minutes: int, day: int) -> None:
    """An item done on day `day` of October, logged at its real length."""
    item = app.do("add", text=f"{title} #CS ~1h")["item"]["id"]
    start = f"2026-10-{day:02d}T10:00"
    end_min = 10 * 60 + minutes
    end = f"2026-10-{day:02d}T{end_min // 60:02d}:{end_min % 60:02d}"
    app.at(end).do("log", id=item, start=start, end=end)  # logged once it's done
    app.do("done", id=item)


def new_length(app: App, title: str = "problem set 9") -> dict:
    return app.do("add", text=f"{title} #CS")["item"]["estimate"]


def test_a_break_teaches_nothing(app: App) -> None:
    """A sick week is a break (Light or Off): what's timed then isn't how long things take."""
    app.at("2026-09-30T09:00").do("vacation_add", name="Sick", start="2026-10-01", end="2026-10-14", mode="light")
    for n in range(8):
        finish(app, f"problem set {n + 1}", 400, n + 1)
    app.at("2026-10-12T09:00")
    # an Assignment's usual 2h and how far off that tends to be, as with nothing timed
    assert new_length(app) == {"method": "usual", "like": 0, "range": [30, 330]}


def test_push_and_easy_days_teach_lengths_too(app: App) -> None:
    """23 Nov, your answer ("Count every day"): a task takes as long on a Push or Easy day as on any other; they were
    left out, and Insights said what you timed then "didn't count" (Friday Notes: "completed on push/easy days were
    not recorded")."""
    app.at("2026-09-30T09:00").do("pace", name="Push", until="2026-10-04")
    app.do("pace", name="Easy", start="2026-10-05", until="2026-10-09")
    for n in range(8):
        finish(app, f"problem set {n + 1}", 180, n + 1)
    app.at("2026-10-12T09:00")
    assert new_length(app)["range_min"] == [180, 180] and new_length(app)["like"] == 5


def test_hours_where_planned_work_keeps_slipping_get_a_price_once_approved(app: App) -> None:
    for day in (5, 12, 19, 26):  # four Mondays: a half hour of the week needs 4 observations
        app.at(f"2026-10-{day:02d}T08:00")
        late = app.do("add", text="deep work @deep ~1h")["item"]["id"]
        early = app.do("add", text="morning work @deep ~1h")["item"]["id"]
        app.do("pin", id=late, start=f"2026-10-{day:02d}T15:00", kind="locked")
        app.do("pin", id=early, start=f"2026-10-{day:02d}T10:00", kind="locked")
        replan(app.conn, app.now_utc)  # 10:00 always happens; 15:00 never does
        app.at(f"2026-10-{day:02d}T18:00").do("review_submit", entries=[
            {"block_key": f"T{late}@2026-10-{day:02d}T15:00", "status": "not_done"},
            {"block_key": f"T{early}@2026-10-{day:02d}T10:00", "status": "done"},
        ])  # fmt: skip
        app.do("drop", id=late)
        app.do("done", id=early)
    app.at("2026-10-28T09:00")
    learn_nightly(app.conn, app.now_utc)
    learned = app.do("learning")["energy"]
    assert learned["worst"] and learned["worst"][0]["time"] in ("15:00", "15:30") and not learned["in_use"]
    weekday, cell = 0, 30  # Monday 15:00
    assert take_snapshot(app.conn, app.now_utc).settings["energy_map"][weekday][cell] == 0
    app.do("learn_module", module="energy", use=True)
    assert take_snapshot(app.conn, app.now_utc).settings["energy_map"][weekday][cell] > 0


def test_a_reset_forgets_the_lengths_timed_before_it(app: App) -> None:
    for n in range(8):
        finish(app, f"problem set {n + 1}", 180, n + 1)
    app.at("2026-10-12T09:00")
    assert new_length(app)["method"] == "similar"
    app.do("learn_reset", module="durations")
    assert new_length(app)["method"] == "usual"


def test_the_learning_query_says_how_many_timed_things_lengths_wait_for(app: App) -> None:
    """Insights' "So far" (27 Oct): lengths are learned from finished things you timed, from the first one (22 Dec;
    five before); done without a time teaches nothing."""
    assert app.do("learning")["progress"]["lengths"] == {"have": 0, "need": 1, "aside": 0}
    for n in range(3):
        finish(app, f"problem set {n + 1}", 90, n + 1)
    untimed = app.do("add", text="essay #CS ~1h")["item"]["id"]
    app.do("done", id=untimed)
    assert app.do("learning")["progress"]["lengths"] == {"have": 3, "need": 1, "aside": 0}
    assert app.do("learning")["progress"]["order"] == {"have": 0, "need": 4}


def test_in_auto_mode_hours_are_used_at_once(app: App) -> None:
    prices = [[0.0] * 48 for _ in range(7)]
    prices[0][40] = 2.0  # Monday 8pm
    kv_set(app.conn, "learned_energy", {"prices": prices, "observations": 5})
    app.do("settings_set", key="learn", value={"energy": "auto"})
    learned = app.do("learning")
    assert learned["energy"]["in_use"] is True
    assert learned["energy"]["worst"] == [{"day": "Mon", "time": "20:00", "price": 2.0}]


# 24 Dec, the audit: the Inbox asked about them with no plain No, only Not now, and it went on asking
# with the learning set to off in Settings.
def test_a_no_to_your_hours_is_remembered(app: App) -> None:
    prices = [[0.0] * 48 for _ in range(7)]
    prices[0][40] = 2.0  # Monday 8pm
    kv_set(app.conn, "learned_energy", {"prices": prices, "observations": 5})
    asked = app.do("learning")
    assert asked["energy"]["declined"] is False
    assert asked["digest"] == ["Planned work often slips around Mon 20:00. Plan less deep work there?"]
    out = app.full("learn_module", payload={"module": "energy", "use": False}, provisional=False)
    assert out.result["message"] == "Friday won't ask about your good and bad hours again"  # it never used them
    assert out.generation is None  # nothing it plans with changed
    keep(app.conn, 1, "learned_energy", {"prices": prices, "observations": 9})  # the next night's
    learned = app.do("learning")
    assert learned["energy"]["declined"] is True and learned["digest"] == []
    app.do("learn_module", module="energy", use=True)  # switched on after all, in Settings
    assert app.do("learning")["energy"] | {"worst": []} == {
        "in_use": True,
        "observations": 9,
        "worst": [],
        "declined": False,
    }
    assert app.do("learn_module", module="energy", use=False)["message"] == "Stopped using learned good and bad hours"


def test_hours_arent_asked_about_with_their_learning_off(app: App) -> None:
    prices = [[0.0] * 48 for _ in range(7)]
    prices[0][40] = 2.0
    kv_set(app.conn, "learned_energy", {"prices": prices, "observations": 5})
    app.do("settings_set", key="learn", value={"energy": "off"})
    learned = app.do("learning")
    assert learned["energy"]["declined"] is True and learned["digest"] == []


def test_lengths_set_to_off_in_settings_are_each_kinds_usual_one(app: App) -> None:
    for n in range(8):
        finish(app, f"problem set {n + 1}", 180, n + 1)
    app.do("settings_set", key="learn", value={"durations": "off"})
    assert new_length(app)["method"] == "usual"
    assert app.do("learning")["durations"] == {"in_use": False, "n": 8}


def test_nothing_is_learned_before_friday_knows_your_timezone(tmp_path: Path) -> None:
    conn = connect(tmp_path / "fresh.db")
    learn_nightly(conn, 0)
    assert kv_get(conn, "learned_energy") is None


def test_using_what_isnt_learned_yet_says_so(app: App) -> None:
    # and keeps your choice (23 Nov: "Nothing learned yet" saved nothing, so the switch sprang back off)
    said = app.do("learn_module", module="energy", use=True)["message"]
    assert said == "On: Friday uses your good and bad hours once it has learned them"


# 22 Nov (a user's tester): "Adjust new estimates automatically" with too few finished things changed nothing, and
# Friday replanned anyway. A change that writes nothing, or only how new items are estimated, asks for no new plan.
def test_the_switch_with_nothing_learned_doesnt_replan(app: App) -> None:
    out = app.full("learn_module", payload={"module": "durations", "use": True}, provisional=False)
    assert out.result["message"] == "New lengths come from what you timed"
    assert out.generation is None and out._placing is None


def test_the_switch_changes_new_items_only_so_no_replan(app: App) -> None:
    for n in range(8):
        finish(app, f"problem set {n + 1}", 180, n + 1)
    app.at("2026-10-12T09:00")
    made = app.do("add", text="problem set 9 #CS")["item"]
    out = app.full("learn_module", payload={"module": "durations", "use": False}, provisional=False)
    assert out.result["message"] == "New lengths are each kind's usual one" and out.generation is None
    assert app.do("item", id=made["id"])["item"]["duration_min"] == made["duration_min"]  # it keeps its length


def test_learned_hours_do_replan(app: App) -> None:
    kv_set(app.conn, "learned_energy", {"prices": [[0.0] * 48 for _ in range(7)], "observations": 1})
    out = app.full("learn_module", payload={"module": "energy", "use": True}, provisional=False)
    assert out.generation is not None and out._placing is not None


# 22 Nov: a tester with 14 timed things was told Friday needed a few more. The count read every timed thing, the
# learner only those on usual-pace days (not a break, not another pace).
def test_the_count_is_what_the_learner_learns_from(app: App) -> None:
    # a break sets timed work aside; any pace counts (23 Nov, "Count every day")
    app.at("2026-09-30T09:00").do("vacation_add", name="Sick", start="2026-10-01", end="2026-10-14", mode="light")
    for n in range(8):
        finish(app, f"problem set {n + 1}", 400, n + 1)
    app.at("2026-10-12T09:00")
    assert app.do("learning")["progress"]["lengths"] == {"have": 0, "need": 1, "aside": 8}
    assert app.do("learning")["durations"] is None  # what it said: nothing to learn from


def test_easy_days_count_in_insights_as_in_the_learner(app: App) -> None:
    """Friday Notes, 23 Nov: "things that were completed on push/easy days were not recorded" — Insights said they
    didn't count."""
    app.do("pace", name="Easy", for_days=14)
    for n in range(8):
        finish(app, f"problem set {n + 1}", 180, n + 1)
    app.at("2026-10-12T09:00")
    assert app.do("learning")["progress"]["lengths"] == {"have": 8, "need": 1, "aside": 0}


def test_what_you_timed_is_learned_at_once_not_overnight(app: App) -> None:
    assert new_length(app)["method"] == "usual"
    finish(app, "problem set 1", 180, 1)
    assert new_length(app)["like"] == 1
    assert app.do("learning")["durations"] == {"in_use": True, "n": 1}


def test_slipping_hours_learned_before_a_move_stay_their_hours(app: App) -> None:
    """19 Dec, the timezone audit: the map read each past half hour in Friday's zone now; after New York -> Los
    Angeles, Monday's 3pm that never happens was learned as noon. Each half hour is read where it was planned."""
    for day in (5, 12, 19, 26):
        app.at(f"2026-10-{day:02d}T08:00")
        late = app.do("add", text="deep work @deep ~1h")["item"]["id"]
        early = app.do("add", text="morning work @deep ~1h")["item"]["id"]
        app.do("pin", id=late, start=f"2026-10-{day:02d}T15:00", kind="locked")
        app.do("pin", id=early, start=f"2026-10-{day:02d}T10:00", kind="locked")
        replan(app.conn, app.now_utc)
        app.at(f"2026-10-{day:02d}T18:00").do("review_submit", entries=[
            {"block_key": f"T{late}@2026-10-{day:02d}T15:00", "status": "not_done"},
            {"block_key": f"T{early}@2026-10-{day:02d}T10:00", "status": "done"},
        ])  # fmt: skip
        app.do("drop", id=late)
        app.do("done", id=early)
    app.at("2026-10-28T09:00")
    app.do("settings_set", key="time", value={"timezone": "America/Los_Angeles", "horizon_days": 3})
    learn_nightly(app.conn, app.now_utc)
    assert app.do("learning")["energy"]["worst"][0]["time"] in ("15:00", "15:30")
