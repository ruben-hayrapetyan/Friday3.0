"""What your calendars and to-do apps have after you go back to a backup (tests/features.toml: backups, 24 Dec; the
restore says "Your calendars aren't touched"). What Friday put there since the backup stays there and comes back in
once, as that calendar's; what was changed or deleted there is so here; what was on its way when the backup was made
and went since isn't sent again. Google and the Mac's calendars are stand-ins."""

from datetime import date
from pathlib import Path

import pytest

from friday.commands.backups import backup
from friday.commands.eventwrites import write_events
from friday.commands.fetching import sync
from friday.commands.google import publish_plan
from friday.integrations import sync as integrations
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import WRITABLE, events, mac_event, post

MINE = "Classes@group"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


@pytest.fixture
def google(app: App) -> FakeGoogle:
    google = FakeGoogle({MINE: [event("a1", "CS 1110 Lecture", "2026-10-22T10:00", "2026-10-22T11:15")]})
    choice = {"read": ["Classes"], "trusted": ["Classes"], "new_events_to": MINE}
    app.do("settings_set", key="gcal", value=choice)
    sync(app.conn, app.now_utc, google=google)
    return google


def night(app: App, tmp_path: Path) -> str:
    return backup(app.conn, tmp_path / "backups", 14, date(2026, 10, 19)).name


def later(app: App, google: FakeGoogle) -> None:
    """A round of the jobs, half an hour on: the calendars are due to be read again."""
    app.now_utc += 30
    sync(app.conn, app.now_utc, google=google)
    write_events(app.conn, app.now_utc, google=google)


def here(app: App) -> list[tuple[str, str]]:
    """Every event in Friday, with when it is there."""
    return sorted((i["title"], i["start_utc"]) for i in app.table("items")
                  if i["when_kind"] == "fixed" and i["status"] == "todo" and i["user_id"] == 1)  # fmt: skip


def there(google: FakeGoogle) -> list[str]:
    return sorted(e["summary"] for e in google.calendars_by_id[MINE])


def dinner(app: App) -> int:
    return app.do("add", title="Dinner", when="fixed", start="2026-10-21T18:00", end="2026-10-21T19:00")["item"]["id"]


LECTURE = ("CS 1110 Lecture", "2026-10-22T14:00Z")


def test_an_event_put_on_a_calendar_since_stays_there_and_comes_back_once(
    app: App, google: FakeGoogle, tmp_path: Path
) -> None:
    file = night(app, tmp_path)
    app.now_utc += 60
    dinner(app)
    later(app, google)
    assert there(google) == ["CS 1110 Lecture", "Dinner"]
    writes = list(google.writes)
    app.do("backup_restore", file=file)
    assert here(app) == [LECTURE]
    for _ in range(3):
        later(app, google)
    assert here(app) == [LECTURE, ("Dinner", "2026-10-21T22:00Z")]
    assert google.writes == writes and there(google) == ["CS 1110 Lecture", "Dinner"]  # nothing sent, nothing doubled


def test_an_event_moved_and_one_deleted_since_are_as_the_calendar_has_them(
    app: App, google: FakeGoogle, tmp_path: Path
) -> None:
    meal = dinner(app)
    later(app, google)
    lecture = next(i["id"] for i in app.table("items") if i["title"] == "CS 1110 Lecture")
    file = night(app, tmp_path)
    app.now_utc += 60
    app.do("edit", id=lecture, start="2026-10-22T12:00", end="2026-10-22T13:15")
    app.do("drop", id=meal)
    later(app, google)
    writes = list(google.writes)
    app.do("backup_restore", file=file)
    later(app, google)
    assert here(app) == [("CS 1110 Lecture", "2026-10-22T16:00Z")] and there(google) == ["CS 1110 Lecture"]
    assert google.writes == writes


def test_an_event_on_its_way_then_and_made_since_isnt_made_twice(app: App, google: FakeGoogle, tmp_path: Path) -> None:
    meal = dinner(app)
    file = night(app, tmp_path)  # before the job sent it
    later(app, google)
    app.do("edit", id=meal, start="2026-10-21T20:00", end="2026-10-21T21:00")
    later(app, google)
    writes = list(google.writes)
    app.do("backup_restore", file=file)
    for _ in range(3):
        later(app, google)
    assert there(google) == ["CS 1110 Lecture", "Dinner"] and google.writes == writes
    assert here(app) == [LECTURE, ("Dinner", "2026-10-22T00:00Z")]  # one, at the calendar's 8pm
    app.do("edit", id=meal, start="2026-10-21T17:00", end="2026-10-21T18:00")  # still tied to its copy there
    later(app, google)
    assert there(google) == ["CS 1110 Lecture", "Dinner"] and google.writes == [*writes, "patch"]


def test_on_a_calendar_you_check_the_move_waits_in_the_inbox(app: App, google: FakeGoogle, tmp_path: Path) -> None:
    app.do("calendar_set", id=MINE, trusted=False)
    meal = dinner(app)
    file = night(app, tmp_path)
    later(app, google)
    app.do("edit", id=meal, start="2026-10-21T20:00", end="2026-10-21T21:00")
    later(app, google)
    app.do("backup_restore", file=file)
    later(app, google)
    later(app, google)
    assert [s["input"]["start"] for s in app.do("inbox")["suggestions"] if s["input"].get("id") == meal] == [
        "2026-10-21T20:00"
    ]
    assert [i for i in here(app) if i[0] == "Dinner"] == [("Dinner", "2026-10-21T22:00Z")]


def test_a_change_on_its_way_then_and_sent_since_doesnt_undo_a_later_one(
    app: App, google: FakeGoogle, tmp_path: Path
) -> None:
    lecture = next(i["id"] for i in app.table("items") if i["title"] == "CS 1110 Lecture")
    app.do("edit", id=lecture, start="2026-10-22T12:00", end="2026-10-22T13:15")
    file = night(app, tmp_path)
    later(app, google)
    app.do("edit", id=lecture, start="2026-10-22T15:00", end="2026-10-22T16:15")
    later(app, google)
    writes = list(google.writes)
    app.do("backup_restore", file=file)
    for _ in range(3):
        later(app, google)
    assert google.writes == writes and here(app) == [("CS 1110 Lecture", "2026-10-22T19:00Z")]


def test_a_change_never_sent_goes_with_what_you_did_and_comes_back_with_today(
    app: App, google: FakeGoogle, tmp_path: Path
) -> None:
    file = night(app, tmp_path)
    app.now_utc += 60
    dinner(app)  # and the internet's gone: it waits
    come_back = app.do("backup_restore", file=file)["come_back"]
    later(app, google)
    assert there(google) == ["CS 1110 Lecture"] and google.writes == []
    app.do("backup_restore", file=come_back)
    later(app, google)
    assert there(google) == ["CS 1110 Lecture", "Dinner"]
    assert here(app) == [LECTURE, ("Dinner", "2026-10-21T22:00Z")]


def test_a_new_event_after_isnt_taken_for_one_that_went(app: App, google: FakeGoogle, tmp_path: Path) -> None:
    """Friday names a new event in Google by its own numbers: the same number, and Google said it had it already."""
    file = night(app, tmp_path)
    app.now_utc += 60
    dinner(app)
    later(app, google)
    app.do("backup_restore", file=file)
    app.do("add", title="Climbing", when="fixed", start="2026-10-23T18:00", end="2026-10-23T19:00")
    later(app, google)
    assert there(google) == ["CS 1110 Lecture", "Climbing", "Dinner"]
    assert [title for title, _ in here(app)] == ["CS 1110 Lecture", "Climbing", "Dinner"]


def test_fridays_own_calendar_shows_the_plan_as_it_is_now(app: App, google: FakeGoogle, tmp_path: Path) -> None:
    app.do("settings_set", key="gcal", value={"publish": True, "publish_debounce_s": 0})
    ahead = {"release": "2026-10-20T09:00", "due": "2026-10-21T17:00", "duration_min": 60}  # not over by then
    app.do("add", title="Essay", **ahead)
    app.do("replan")
    file = night(app, tmp_path)
    assert publish_plan(app.conn, app.now_utc, google=google)
    (own,) = [c for c in google.calendars_by_id if c != MINE]
    app.do("add", title="Laundry", **ahead)
    app.do("replan")
    app.now_utc += 60
    assert publish_plan(app.conn, app.now_utc, google=google)
    assert {e["summary"] for e in google.calendars_by_id[own]} >= {"Essay", "Laundry"}
    app.do("backup_restore", file=file)
    app.now_utc += 60
    assert publish_plan(app.conn, app.now_utc, google=google)  # the same calendar, not another "Friday"
    assert [c for c in google.calendars_by_id if c != MINE] == [own]
    said = {e["summary"] for e in google.calendars_by_id[own]}
    assert "Essay" in said and "Laundry" not in said


def test_the_macs_calendars_too(app: App, tmp_path: Path) -> None:
    app.do("settings_set", key="gcal", value={"new_events_to": WRITABLE["id"]})
    post(app, [WRITABLE], [])
    meal = dinner(app)
    file = night(app, tmp_path)  # on its way to the Mac app
    (job,) = app.do("mac_writes")
    made = mac_event("m1", WRITABLE["id"], "Dinner", "2026-10-21T18:00", "2026-10-21T19:00")
    app.do("mac_written", id=job["id"], ok=True, event=made)
    app.do("backup_restore", file=file)
    assert app.do("mac_writes") == []  # the Mac app isn't asked to make it again
    post(app, [WRITABLE], [made])
    sync(app.conn, app.now_utc)
    assert [title for title, _ in here(app)] == ["Dinner"] and events(app)["Dinner"]["id"] == meal


def test_a_done_sent_to_a_to_do_app_since_isnt_sent_again(app: App, tmp_path: Path) -> None:
    app.conn.execute("INSERT INTO sources (id, kind, name) VALUES (3, 'todoist', 'Todoist')")
    for task in ("t1", "t2"):
        waiting = "INSERT INTO source_writes (source_id, external_id, op, created_utc) VALUES (3, ?, 'done', ?)"
        app.conn.execute(waiting, [task, "2026-10-19T12:00Z"])
    file = night(app, tmp_path)
    app.conn.execute("UPDATE source_writes SET done_utc = '2026-10-19T13:00Z' WHERE external_id = 't1'")
    app.do("backup_restore", file=file)
    waiting = [w["external_id"] for w in app.table("source_writes") if w["done_utc"] is None]
    assert waiting == ["t2"]


def test_everything_is_read_again_within_a_minute(app: App, google: FakeGoogle, tmp_path: Path) -> None:
    integrations.READ_NOW.clear()
    app.do("backup_restore", file=night(app, tmp_path))
    kept = {r["key"] for r in app.table("kv")}
    assert {"sync_now", "integrations_now"} <= kept and integrations.READ_NOW.is_set()
    integrations.READ_NOW.clear()
