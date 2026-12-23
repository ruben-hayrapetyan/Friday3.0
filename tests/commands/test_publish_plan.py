"""Publishing the plan to Google (commands/google.py) at the edges: a new plan waits out the debounce after the last
publish, and with no Google account connected nothing is sent."""

from pathlib import Path
from typing import Any

import pytest

from friday.commands.google import publish_plan
from friday.planner.service import replan
from friday.planner.store import kv_get
from friday.sim.fakes import Events, FakeGoogle
from tests.commands.helpers import App, new_app


def planned(tmp_path: Path, debounce_s: int) -> App:
    app = new_app(tmp_path)
    app.do("add", text="essay due wed 17:00 ~3h")
    replan(app.conn, app.now_utc)
    app.do("settings_set", key="gcal", value={"publish": True, "publish_debounce_s": debounce_s})
    return app


def test_a_new_plan_waits_out_the_debounce_after_the_last_publish(tmp_path: Path) -> None:
    app = planned(tmp_path, 600)
    google = FakeGoogle()
    assert publish_plan(app.conn, app.now_utc, google=google)
    replan(app.conn, app.now_utc + 1)
    assert not publish_plan(app.conn, app.now_utc + 5, google=google)  # 5 minutes of the 10
    assert publish_plan(app.conn, app.now_utc + 11, google=google)


def test_with_no_google_account_nothing_is_published(tmp_path: Path) -> None:
    app = planned(tmp_path, 0)
    assert not publish_plan(app.conn, app.now_utc, google={})


# 23 Dec, the audit: a first publish cut off part way (a rate limit, a dropped connection) forgot the calendar it had
# just made, and each try, a minute apart, left another half-filled "Friday" in the account.
class CutOff(FakeGoogle):
    """Google, dropping the connection at the `fails`th event it's given."""

    def __init__(self, fails: int) -> None:
        super().__init__()
        self.fails, self.given = fails, 0

    def events(self) -> Events:
        return Dropping(self)


class Dropping(Events):
    google: CutOff

    def insert(self, calendarId: str, body: dict[str, Any]) -> Any:  # noqa: N803 (Google's name)
        self.google.given += 1
        if self.google.given == self.google.fails:
            raise ConnectionError("the connection dropped")
        return super().insert(calendarId, body)


def test_a_first_publish_cut_off_goes_on_with_the_calendar_it_made(tmp_path: Path) -> None:
    app = planned(tmp_path, 600)
    app.do("add", text="lab report due thu 17:00 ~4h")
    replan(app.conn, app.now_utc)
    google = CutOff(fails=2)
    with pytest.raises(ConnectionError):
        publish_plan(app.conn, app.now_utc, google=google)
    (friday,) = google.calendars_by_id
    google.fails = google.given + 1  # and again
    with pytest.raises(ConnectionError):
        publish_plan(app.conn, app.now_utc + 1, google=google)
    assert publish_plan(app.conn, app.now_utc + 2, google=google)  # not held back as if it had been published
    assert list(google.calendars_by_id) == [friday]
    planned_now = [b for b in app.table("blocks") if b["plan_id"] == app.table("plans")[-1]["id"]]
    assert len(google.calendars_by_id[friday]) == len(planned_now)
    assert not publish_plan(app.conn, app.now_utc + 3, google=google)  # the plan it has


def test_a_later_publish_cut_off_keeps_what_was_published_last(tmp_path: Path) -> None:
    app = planned(tmp_path, 0)
    google = CutOff(fails=0)
    assert publish_plan(app.conn, app.now_utc, google=google)
    before = kv_get(app.conn, "gcal_publish", {})
    app.do("add", text="lab report due thu 17:00 ~4h")
    replan(app.conn, app.now_utc)
    google.fails = google.given + 1
    with pytest.raises(ConnectionError):
        publish_plan(app.conn, app.now_utc + 1, google=google)
    assert kv_get(app.conn, "gcal_publish", {}) == before


# 23 Dec, the audit: the calendar read "Prep" where the app reads "Prep: CS Final" (4 Dec, the user: "everything should
# have the associated project/exam name with it").
def test_a_block_is_named_as_friday_names_it(tmp_path: Path) -> None:
    app = planned(tmp_path, 0)
    exam = app.do("add", title="CS Final", preset="Exam", start="2026-10-23T19:30", end="2026-10-23T21:00")["item"][
        "id"
    ]
    app.do("add", title="Prep", preset="Exam prep", due="2026-10-23T19:30", duration_min=60, before=[exam])
    project = app.do("add", title="Thesis", preset="Project", due="2026-10-23T17:00")["item"]["id"]
    app.do("add", title="Outline", parent_id=project, duration_min=60)
    replan(app.conn, app.now_utc)
    google = FakeGoogle()
    assert publish_plan(app.conn, app.now_utc, google=google)
    named = {b["title"] for b in app.do("plan")["blocks"]}
    assert {"Prep: CS Final", "Outline: Thesis", "essay"} <= named
    assert {e["summary"] for events in google.calendars_by_id.values() for e in events} == named
    app.do("settings_set", key="mac_plan", value=True)
    assert {b["title"] for b in app.do("mac_plan")["blocks"]} == named
