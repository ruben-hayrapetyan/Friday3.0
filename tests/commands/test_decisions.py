"""What only you can decide, in the Inbox (27 Oct: "remove notifications and put that under review… decisions but in
the inbox with a notification symbol"): late work and locks that make work late, each answered once, asked again
only when it gets an hour worse. Monday 2026-10-19, 9am, in New York."""

import json
from pathlib import Path

import pytest

from friday.commands.decisions import answered, spoken
from friday.core.items import FieldError
from friday.planner.store import kv_get
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=3)


def wall(app: App, start: str, end: str) -> None:
    app.do("add", title="busy", when="fixed", start=start, end=end)


def asked(app: App, kind: str) -> list[dict]:
    return [d for d in app.do("status")["decisions"] if d["kind"] == kind]


def locked(app: App, title: str, start: str, end: str, minutes: int = 60) -> int:
    chore = app.do("add", title=title, duration_min=minutes)["item"]["id"]
    app.full("pin", payload={"id": chore, "start": start, "end": end}, provisional=False)
    app.do("replan")
    return next(p["id"] for p in app.table("pins") if p["item_id"] == chore)


def test_work_that_will_be_late_is_one_decision_naming_each_thing(app: App) -> None:
    wall(app, "2026-10-19T09:00", "2026-10-19T23:30")
    essay = app.do("add", text="essay due mon 18:00 ~2h")["item"]["id"]
    lab = app.do("add", text="lab report due mon 20:00 ~1h")["item"]["id"]
    app.do("replan")
    late = asked(app, "late")
    assert [d["key"] for d in late] == ["late"]
    assert late[0]["title"] == "2 things will be late"
    assert [i["item_id"] for i in late[0]["items"]] == [essay, lab]  # soonest due first
    assert late[0]["hours"] > 0


def test_leaving_work_late_isnt_asked_again_that_day_then_only_if_an_hour_later(app: App) -> None:
    wall(app, "2026-10-19T09:00", "2026-10-19T23:30")
    essay = app.do("add", text="essay due mon 18:00 ~2h")["item"]["id"]
    app.do("replan")
    assert asked(app, "late")[0]["title"] == "essay will be late"
    assert app.do("late_accept", item_ids=[essay])["message"] == "Left it late"
    assert asked(app, "late") == []
    wall(app, "2026-10-20T07:30", "2026-10-20T12:00")  # the morning after goes too: hours later
    app.do("replan")
    assert asked(app, "late") == []  # not again the same day, however much later (19 Nov, H: a day, then if later)
    app.at("2026-10-20T08:59")
    assert asked(app, "late") == []
    app.at("2026-10-20T09:00")  # a day on, and it's hours later than when you answered: asked again
    app.do("replan")
    assert [i["item_id"] for i in asked(app, "late")[0]["items"]] == [essay]


# 19 Nov, a user (IMG_3435): "this message from friday has shown up in the inbox multiple times, lowkey anywhere from
# 3-5 times in the last few hours alone, essentially every time I add something to the plan". Each add made the late
# work an hour later, which asked again; and leaving one thing late forgot the answers for things not late just then.


def test_adding_things_after_leaving_it_late_doesnt_ask_again_that_day(app: App) -> None:
    wall(app, "2026-10-19T09:00", "2026-10-19T23:30")
    draft = app.do("add", text="edit article draft due mon 18:00 ~2h")["item"]["id"]
    app.do("replan")
    app.do("late_accept", item_ids=[draft])
    for hour, title in enumerate(["read ch 4 ~2h", "problem set due tue 9:00 ~2h", "email TA ~1h", "slides ~2h"]):
        app.at(f"2026-10-19T{10 + hour}:00")
        app.do("add", text=title)
        app.do("replan")
        assert draft not in {i["item_id"] for d in asked(app, "late") for i in d["items"]}, title


def test_leaving_one_thing_late_keeps_your_answer_for_another_not_late_just_then(app: App) -> None:
    wall(app, "2026-10-19T09:00", "2026-10-19T23:30")
    essay = app.do("add", text="essay due mon 18:00 ~2h")["item"]["id"]
    app.do("replan")
    app.do("late_accept", item_ids=[essay])
    app.do("edit", id=essay, due="2026-10-22T18:00")  # not late for now
    lab = app.do("add", text="lab due mon 20:00 ~1h")["item"]["id"]
    app.do("replan")
    app.do("late_accept", item_ids=[lab])
    app.do("edit", id=essay, due="2026-10-19T18:00")  # late again, the same day
    app.do("replan")
    assert essay not in {i["item_id"] for d in asked(app, "late") for i in d["items"]}


def test_an_answer_goes_when_its_work_is_done_or_dropped(app: App) -> None:
    wall(app, "2026-10-19T09:00", "2026-10-19T23:30")
    essay = app.do("add", text="essay due mon 18:00 ~2h")["item"]["id"]
    lab = app.do("add", text="lab due mon 20:00 ~1h")["item"]["id"]
    app.do("replan")
    app.do("late_accept", item_ids=[essay, lab])
    app.do("done", id=essay)
    app.do("drop", id=lab)
    other = app.do("add", text="notes due mon 19:00 ~1h")["item"]["id"]
    app.do("replan")
    app.do("late_accept", item_ids=[other])
    assert set(kv_get(app.conn, "late_accepted", {})) == {str(other)}


def test_only_late_work_can_be_left_late(app: App) -> None:
    essay = app.do("add", text="essay due wed ~2h")["item"]["id"]
    app.do("replan")
    with pytest.raises(FieldError, match="isn't late"):
        app.do("late_accept", item_ids=[essay])


def test_the_plan_keeps_a_lock_that_makes_work_late_and_asks(app: App) -> None:
    app.do("add", text="essay due mon 12:00 ~3h one-sitting")
    wall(app, "2026-10-19T12:00", "2026-10-19T23:30")
    pin = locked(app, "call bank", "2026-10-19T10:00", "2026-10-19T11:00")
    assert app.table("plans")[-1]["status"] == "current"  # nothing waits on you
    lock = asked(app, "lock")
    assert [(d["key"], d["pin_id"], d["start"]) for d in lock] == [(f"lock:{pin}", pin, "2026-10-19T10:00")]
    # The essay is one sitting: kept out of 9am–12pm, it waits for the morning after.
    assert lock[0]["detail"].startswith("Locked at Mon 10am, it makes essay finish 22h")


def test_keeping_a_lock_stops_the_question_and_keeps_the_lock(app: App) -> None:
    app.do("add", text="essay due mon 12:00 ~3h one-sitting")
    wall(app, "2026-10-19T12:00", "2026-10-19T23:30")
    pin = locked(app, "call bank", "2026-10-19T10:00", "2026-10-19T11:00")
    app.do("lock_keep", pin_ids=[pin])
    app.do("replan")
    assert asked(app, "lock") == []
    assert next(p for p in app.table("pins") if p["id"] == pin)["kind"] == "locked"


@pytest.mark.parametrize(("due", "asks"), [("12:20", False), ("12:10", True)])
def test_a_lock_costing_under_a_quarter_hour_isnt_asked_about(app: App, due: str, asks: bool) -> None:
    """27 Oct: A4dd's hold made work a minute later ("+0.02 h") and the plan waited on it. Here the lock pushes the
    essay's last half hour to 12–12:30: 10 minutes late isn't asked about, 20 minutes is."""
    app.do("add", text=f"essay due mon {due} ~3h")
    wall(app, "2026-10-19T12:30", "2026-10-19T23:30")
    locked(app, "call bank", "2026-10-19T11:30", "2026-10-19T12:00", minutes=30)
    assert bool(asked(app, "lock")) is asks


def test_only_a_lock_that_is_asked_about_can_be_kept(app: App) -> None:
    pin = locked(app, "call bank", "2026-10-19T10:00", "2026-10-19T11:00")
    with pytest.raises(FieldError, match="isn't making work late"):
        app.do("lock_keep", pin_ids=[pin])


def test_letting_a_lock_move_needs_a_lock() -> None:
    from friday.api.commands import ResolveInput

    with pytest.raises(ValueError):
        ResolveInput.model_validate({})


@pytest.mark.parametrize(
    ("answers", "key", "hours", "stands"),
    [
        ({}, 5, 2.0, False),  # never answered
        ({"5": 2.0}, 5, 2.0, True),
        ({"5": 2.0}, 5, 2.9, True),  # later, but not an hour later
        ({"5": 2.0}, 5, 3.0, False),  # an hour later: asked again
        ({"5": 2.0}, 5, 0.5, True),  # better since
        ({"-1509": 0.3}, -1509, 0.3, True),  # an event's hold
    ],
)
def test_an_answer_stands_until_it_costs_an_hour_more(answers: dict, key: int, hours: float, stands: bool) -> None:
    assert answered(answers, key, hours) is stands


@pytest.mark.parametrize(("hours", "said"), [(0.02, "1 min"), (0.25, "15 min"), (1, "1h"), (1.17, "1h 10m"), (8, "8h")])
def test_how_much_later_is_said(hours: float, said: str) -> None:
    assert spoken(hours) == said


def test_leaving_it_late_stands_a_day_then_until_an_hour_later() -> None:
    """19 Nov (a user's note, your choice "A day, then only if later"): each answer keeps when it was given."""
    answers = {"7": {"hours": 5.0, "at": 1000}}
    assert answered(answers, 7, 30.0, 1000 + 1439)  # within the day, however much later
    assert not answered(answers, 7, 6.0, 1000 + 1440)  # a day on and an hour later: asked again
    assert answered(answers, 7, 5.5, 1000 + 1440)  # a day on, not an hour later: still stands
    assert not answered(answers, 8, 1.0, 1000)  # never answered


# 23 Dec, the audit: "Keep" was remembered by the lock's number, and a lock taken away gives its number to the next: a
# new lock, on other work, that made something late was never asked about. An answer is about that work at that time.


def two_locks(app: App) -> int:
    """The bank call locked at 10am, which makes the essay late; kept. Its number is the newest."""
    app.do("add", text="essay due mon 12:00 ~3h one-sitting")
    wall(app, "2026-10-19T12:00", "2026-10-19T23:30")
    pin = locked(app, "call bank", "2026-10-19T10:00", "2026-10-19T11:00")
    app.do("lock_keep", pin_ids=[pin])
    app.do("replan")
    assert asked(app, "lock") == []
    return pin


def test_a_new_lock_with_an_old_ones_number_is_asked_about(app: App) -> None:
    pin = two_locks(app)
    app.do("unpin", id=next(p["item_id"] for p in app.table("pins") if p["id"] == pin))
    again = locked(app, "call home", "2026-10-19T10:30", "2026-10-19T11:30")
    assert again == pin  # the number, given out again
    assert [d["title"] for d in asked(app, "lock")] == ["Keep call home where you locked it?"]


def test_a_kept_lock_dragged_elsewhere_is_asked_about_there(app: App) -> None:
    pin = two_locks(app)
    call = next(p["item_id"] for p in app.table("pins") if p["id"] == pin)
    app.do("pin", id=call, start="2026-10-19T10:30", end="2026-10-19T11:30", kind="locked")
    app.do("replan")
    assert [d["start"] for d in asked(app, "lock")] == ["2026-10-19T10:30"]


def test_answers_about_locks_that_are_gone_arent_kept(app: App) -> None:
    pin = two_locks(app)
    app.do("unpin", id=next(p["item_id"] for p in app.table("pins") if p["id"] == pin))
    app.do("lock_keep", pin_ids=[])
    assert json.loads(next(k["value"] for k in app.table("kv") if k["key"] == "locks_kept")) == {}


# 24 Dec, the audit: an event that holds a task's time is a lock too, and "Keep it" there was remembered by when the
# hold starts, which is the current quarter hour once the event is under way: the question came back, with its badge,
# every quarter of an hour. An event's hold is that event and that task.


def held_late(app: App, title: str = "design doc") -> tuple[int, int]:
    """An event from 10am to 1pm that is a task's time, which makes the essay late: the event and the task."""
    app.do("add", text="essay due mon 14:00 ~2h one-sitting")
    wall(app, "2026-10-19T14:00", "2026-10-19T23:30")
    task = app.do("add", title=title, duration_min=180)["item"]["id"]
    event = app.do("add", title="A4dd", when="fixed", start="2026-10-19T10:00", end="2026-10-19T13:00")["item"]["id"]
    app.do("event_hold", id=event, task_id=task)
    app.do("replan")
    assert [d["pin_id"] for d in asked(app, "lock")] == [-event]
    return event, task


def test_an_events_hold_you_kept_isnt_asked_about_again_while_the_event_runs(app: App) -> None:
    event, _ = held_late(app)
    app.do("lock_keep", pin_ids=[-event])
    for at in ("09:30", "10:01", "10:16", "10:31"):
        app.at(f"2026-10-19T{at}").do("replan")
        assert asked(app, "lock") == [], at
    app.do("lock_keep", pin_ids=[])  # an answer goes with its hold, and this one is there still
    assert len(kv_get(app.conn, "locks_kept", {})) == 1


def test_the_same_event_held_for_other_work_is_asked_about_anew(app: App) -> None:
    event, _ = held_late(app)
    app.do("lock_keep", pin_ids=[-event])
    other = app.do("add", title="slides", duration_min=180)["item"]["id"]
    app.do("event_hold", id=event, task_id=other)
    app.do("replan")
    assert [d["title"] for d in asked(app, "lock")] == ["Keep slides where you locked it?"]


@pytest.mark.parametrize("gone", ["let go", "deleted", "skipped", "held for other work", "task done"])
def test_a_hold_thats_gone_isnt_asked_about_until_the_next_plan(app: App, gone: str) -> None:
    """24 Dec, the audit: let go of, or its event deleted, the question and its badge stayed until Friday had planned
    again; for a lock of yours that was put right the day before."""
    event, task = held_late(app)
    if gone == "let go":
        app.do("event_hold", id=event, task_id=None)
    elif gone == "deleted":
        app.do("drop", id=event)
    elif gone == "skipped":
        app.do("event_choice", id=event, choice="skip")
    elif gone == "held for other work":
        other = app.do("add", title="slides", duration_min=180)["item"]["id"]
        app.do("event_hold", id=event, task_id=other)
    else:
        app.do("done", id=task)
    assert asked(app, "lock") == []
