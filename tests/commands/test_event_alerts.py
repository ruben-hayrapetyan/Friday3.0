"""An event's alert, set on the event (21 Dec, approved: UI/goals-4-2/notifications.html, "alerts belong to each
event", as Apple's Calendar has them). Minutes before it starts; none at all is "no alert". An event you make starts
at 10 minutes before, an all-day one the day before at 9am (15 hours before its midnight); you change it on the event.
Only events have one: to-dos are planned, not alerted.

Black box: Monday 19 Oct 2026, 9am in New York.
"""

from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def event(app: App, **fields: object) -> dict:
    return app.do("add", title="Advisor meeting", when="fixed", start="2026-10-20T17:00", end="2026-10-20T17:30",
                  **fields)["item"]  # fmt: skip


def test_an_event_you_make_alerts_10_minutes_before(app: App) -> None:
    assert event(app)["alert_min"] == 10


def test_an_all_day_one_the_day_before_at_9am(app: App) -> None:
    day = app.do("add", title="Remy's Birthday", when="fixed", start="2026-10-22T00:00", end="2026-10-23T00:00")["item"]
    assert day["alert_min"] == 15 * 60


def test_one_you_say_is_kept_and_none_is_no_alert(app: App) -> None:
    assert event(app, alert_min=30)["alert_min"] == 30
    assert event(app, alert_min=0)["alert_min"] == 0  # at its start
    assert event(app, alert_min=None)["alert_min"] is None  # none at all


def test_changed_and_taken_off_on_the_event(app: App) -> None:
    made = event(app)
    assert app.do("edit", id=made["id"], alert_min=60)["item"]["alert_min"] == 60
    assert app.do("edit", id=made["id"], alert_min=None)["item"]["alert_min"] is None
    assert app.do("edit", id=made["id"], title="Advisor meeting (moved)")["item"]["alert_min"] is None  # kept as is


def test_a_to_do_has_none(app: App) -> None:
    todo = app.do("add", title="Essay", duration_min=120, due="2026-10-21T17:00")["item"]
    assert todo["alert_min"] is None


def test_every_time_of_a_repeating_event_has_its_alert(app: App) -> None:
    app.do("add", title="Lecture", when="fixed", start="2026-10-20T14:00", end="2026-10-20T15:15", every="week",
           alert_min=15)  # fmt: skip
    lectures = [r for r in app.table("items") if r["title"] == "Lecture"]
    assert len(lectures) >= 2 and {r["alert_min"] for r in lectures} == {15}


def test_the_plan_says_each_events_alert(app: App) -> None:
    made = event(app, alert_min=5)
    plan = app.do("plan", start="2026-10-20T00:00", end="2026-10-21T00:00")
    assert next(f for f in plan["fixed"] if f["id"] == made["id"])["alert_min"] == 5


def test_a_repeats_alert_changed_for_this_one_or_from_this_one_on(app: App) -> None:
    """As the approved mockup says it: a repeat's every time's, unless you change it for "this one" only."""
    app.do("add", title="Lecture", when="fixed", start="2026-10-20T14:00", end="2026-10-20T15:15", every="week",
           alert_min=15)  # fmt: skip

    def lectures() -> list[dict]:
        return sorted((r for r in app.table("items") if r["title"] == "Lecture"), key=lambda r: r["start_utc"])

    first, second, third = lectures()[:3]
    app.do("edit", id=second["id"], alert_min=30)  # this one
    assert [r["alert_min"] for r in lectures()[:3]] == [15, 30, 15]
    app.do("edit", id=third["id"], alert_min=None, from_date=third["start_utc"][:10])  # from this one on
    after = lectures()
    assert after[0]["alert_min"] == 15 and after[1]["alert_min"] == 30
    assert {r["alert_min"] for r in after[2:]} == {None}


def test_the_phones_snapshot_says_it_keeps_alerts_and_each_events(app: App) -> None:
    """The phone shows an event's Alert row only for a Mac that keeps them (an older one's snapshot doesn't say)."""
    made = event(app, alert_min=30)
    snapshot = app.do("phone_snapshot")
    assert snapshot["alerts"] is True
    assert next(f for f in snapshot["plan"]["fixed"] if f["id"] == made["id"])["alert_min"] == 30


def test_inbox_notifications_are_one_switch_on_to_start(app: App) -> None:
    """Settings → Inbox notifications (21 Dec, approved): on to start, for all devices; the brief kept with it."""
    assert app.do("settings")["notify"]["inbox"] is True
    app.do("settings_set", key="notify", value={**app.do("settings")["notify"], "inbox": False})
    notify = app.do("settings")["notify"]
    assert notify["inbox"] is False and notify["morning_brief"] is True
