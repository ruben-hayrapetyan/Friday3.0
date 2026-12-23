"""An event the Mac app has just made for Friday stays when the sync job reads the Mac's last posted reading, taken
before it was made (6 Dec: test_delete_repeat_system failed on debian: a minute's job read the reading from before
the birthday was made, took the birthday for gone and dropped it, so deleting it later asked the Mac for nothing). An
event gone in a reading taken after it was made is still dropped."""

from pathlib import Path

import pytest

from friday.commands.fetching import sync
from friday.planner.store import kv_get
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import GMAIL, SINCE, UNTIL, events, mac_event, post, written

MEETING = dict(eid="new1", cid="gmail-cal", title="CUAI meeting", start="2026-10-24T16:00", end="2026-10-24T17:00")


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)
    post(app, [GMAIL], [])
    app.do("settings_set", key="gcal", value={"new_events_to": "gmail-cal"})
    return app


def posted_unread(app: App, calendar_events: list[dict]) -> None:
    """The Mac app posts a reading; the job hasn't read it yet."""
    app.do("mac_sync", calendars=[GMAIL], events=calendar_events, since=SINCE, until=UNTIL)


def make_meeting(app: App) -> dict:
    made = app.do("add", title="CUAI meeting", when="fixed", start="2026-10-24T16:00", end="2026-10-24T17:00")["item"]
    (job,) = app.do("mac_writes")
    written(app, job, **MEETING)
    return made


def test_made_after_the_reading_was_posted_it_stays_when_the_job_reads_it(app: App) -> None:
    posted_unread(app, [])  # before the meeting was made
    made = make_meeting(app)
    sync(app.conn, app.now_utc + 1)
    assert [i["id"] for i in events(app).values()] == [made["id"]]
    assert app.do("inbox")["suggestions"] == [] and app.do("mac_writes") == []


def test_the_last_reading_has_it_once_however_often_it_is_reported(app: App) -> None:
    """Glass-box: the posted reading gains the event, and a second report of the same change adds nothing."""
    make_meeting(app)
    (job,) = [j for j in app.table("event_writes") if j["done_utc"]]
    app.do("mac_written", id=job["id"], ok=True, event=mac_event(**MEETING))  # "Already saved"
    mine = kv_get(app.conn, "mac_events", {}, 1)["gmail-cal"]
    assert [e["id"] for e in mine] == ["new1"]


def test_gone_from_a_reading_taken_after_it_was_made_it_is_dropped(app: App) -> None:
    made = make_meeting(app)
    post(app, [GMAIL], [], minutes_later=1)  # deleted in Calendar since
    assert made["id"] not in [i["id"] for i in events(app).values()]


def test_in_a_reading_taken_after_it_was_made_it_is_the_same_event(app: App) -> None:
    made = make_meeting(app)
    post(app, [GMAIL], [mac_event(**MEETING)], minutes_later=1)
    assert [i["id"] for i in events(app).values()] == [made["id"]] and app.do("inbox")["suggestions"] == []


def test_a_yearly_birthday_made_then_deleted_here_is_deleted_on_the_mac(app: App) -> None:
    """The system test's case, at the job's minute between the two."""
    posted_unread(app, [])
    made = app.do("add", title="Remy's Birthday", when="fixed", start="2026-10-22T00:00", end="2026-10-23T00:00",
                  every="rrule:FREQ=YEARLY", after=[], before=[], exceptions=[])  # fmt: skip
    (create,) = [j for j in app.do("mac_writes") if j["op"] == "create"]
    app.do("mac_written", id=create["id"], ok=True, event={
        "id": "ray1@1", "calendar": "gmail-cal", "title": "Remy's Birthday", "start": create["start"],
        "end": create["end"], "all_day": True})  # fmt: skip
    sync(app.conn, app.now_utc + 1)
    app.do("series_delete", id=made["series_id"])
    (gone,) = app.do("mac_writes")
    assert gone["op"] == "delete_from" and gone["calendar"] == "gmail-cal"


def test_made_while_the_ai_sorts_the_reading_it_stays(app: App) -> None:
    """23 Dec, the audit: new events take the AI seconds to sort; an event the Mac app finished making meanwhile
    wasn't in the list read before, and was dropped as deleted. On the calendar being sorted, and on one read after
    it in the same pass."""
    from tests.ingest.fakes import FakeClient

    work = GMAIL | {"id": "work-cal", "name": "Work"}
    post(app, [GMAIL, work], [])

    class Sorting(FakeClient):
        def create(self, **request: object) -> object:
            if not self.calls:
                make_meeting(app)
                app.do("settings_set", key="gcal", value={"new_events_to": "work-cal"})
                app.do("add", title="Standup", when="fixed", start="2026-10-24T10:00", end="2026-10-24T10:15")
                (job,) = app.do("mac_writes")
                written(app, job, eid="new2", cid="work-cal", title="Standup", start="2026-10-24T10:00",
                        end="2026-10-24T10:15")  # fmt: skip
            return super().create(**request)

    app.do("mac_sync", calendars=[GMAIL, work], since=SINCE, until=UNTIL, events=[
        mac_event("e1", "gmail-cal", "Lecture", "2026-10-22T10:00", "2026-10-22T11:00")])  # fmt: skip
    sync(app.conn, app.now_utc + 1, client=Sorting({"items": []}))
    assert set(events(app)) == {"Lecture", "CUAI meeting", "Standup"}
    post(app, [GMAIL, work], [mac_event("e1", "gmail-cal", "Lecture", "2026-10-22T10:00", "2026-10-22T11:00")],
         minutes_later=5)  # fmt: skip
    assert set(events(app)) == {"Lecture"}  # really gone from a later reading: dropped, as before
