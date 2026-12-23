"""What accepting a suggested event would do (29 Oct: "when i am looking at whether to accept or decline events, can
you provide an idea of the repercussions of accepting/declining the event?"): the events it clashes with, the work
planned in its time, and the work it makes later. Monday 19 Oct 2026, 9am."""

from pathlib import Path
from typing import Any

import pytest

from friday.commands.suggesting import suggest
from friday.core.items import FieldError
from friday.ingest.ics import Proposed
from friday.planner.service import replan
from friday.planner.store import load_settings
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def suggested(app: App, fields: dict[str, Any]) -> int:
    app.do("document_add", name="mail.txt", content="an invitation")
    raw = app.table("raw_inputs")[-1]["id"]
    proposals = [Proposed("add", fields, fixed="start" in fields)]
    suggest(app.conn, load_settings(app.conn, 1), app.now_utc, 1, raw, proposals, False, "Mail")
    return app.table("suggestions")[-1]["id"]


def screening(start: str = "2026-10-19T19:00", end: str = "2026-10-19T21:00") -> dict[str, Any]:
    return {"title": "Film screening", "preset": "Event", "start": start, "end": end}


def test_it_names_the_events_it_clashes_with_and_the_work_in_its_time(app: App) -> None:
    app.do("add", title="Chess Club", when="fixed", start="2026-10-19T18:00", end="2026-10-19T20:00")
    app.do("add", title="Essay", due="2026-10-19T23:00", duration_min=600, preset="Assignment")
    replan(app.conn, app.now_utc)
    out = app.do("suggestion_effect", id=suggested(app, screening()))
    assert out["event"] is True
    assert [(c["title"], c["start"], c["end"]) for c in out["clashes"]] == [
        ("Chess Club", "2026-10-19T18:00", "2026-10-19T20:00")
    ]
    planned = [b for b in app.do("plan")["blocks"] if b["start"] < "2026-10-19T21:00" and b["end"] > "2026-10-19T19:00"]
    assert [t["title"] for t in out["takes"]] == [b["title"] for b in planned]


def test_it_says_what_work_would_be_later_for_it(app: App) -> None:
    app.do("add", title="Essay", due="2026-10-19T21:00", duration_min=240, preset="Assignment")  # fits today
    replan(app.conn, app.now_utc)
    assert app.do("status")["late"] == {}
    out = app.do("suggestion_effect", id=suggested(app, screening("2026-10-19T09:30", "2026-10-19T20:30")))  # all day
    (essay,) = out["later"]
    assert essay["title"] == "Essay" and essay["hours"] >= 2 and essay["due"] == "2026-10-19T21:00"


def test_work_due_before_it_starts_is_never_said_to_be_later(app: App) -> None:
    app.do("add", title="Lab report", due="2026-10-19T15:00", duration_min=600, preset="Assignment")
    replan(app.conn, app.now_utc)
    out = app.do("suggestion_effect", id=suggested(app, screening()))
    assert out["later"] == []


def test_an_edited_time_is_the_one_weighed(app: App) -> None:
    app.do("add", title="Chess Club", when="fixed", start="2026-10-19T18:00", end="2026-10-19T20:00")
    sid = suggested(app, screening())
    out = app.do("suggestion_effect", id=sid, start="2026-10-19T21:00", end="2026-10-19T22:00")
    assert out["clashes"] == []


def test_a_task_or_an_answered_suggestion_says_nothing(app: App) -> None:
    sid = suggested(app, {"title": "PS 5", "preset": "Assignment", "due": "2026-10-23T23:59"})
    assert app.do("suggestion_effect", id=sid) == {"event": False, "clashes": [], "takes": [], "later": []}
    app.do("suggestion_reject", id=sid)
    with pytest.raises(FieldError, match="no pending suggestion"):
        app.do("suggestion_effect", id=sid)


def test_an_edited_time_that_ends_before_it_starts_is_refused(app: App) -> None:
    with pytest.raises(FieldError, match="the event ends before it starts"):
        app.do("suggestion_effect", id=suggested(app, screening()), start="2026-10-19T21:00", end="2026-10-19T19:00")


# 23 Nov, the agreement check: "Takes the time planned for X" read the saved plan's blocks of any item, so until the
# next plan it named work you'd just finished or deleted, which the calendar no longer showed.
@pytest.mark.parametrize("gone", ["done", "drop"])
def test_finished_or_deleted_work_isnt_said_to_be_in_its_time(app: App, gone: str) -> None:
    essay = app.do("add", title="Essay", due="2026-10-19T23:00", duration_min=600, preset="Assignment")["item"]["id"]
    replan(app.conn, app.now_utc)
    sid = suggested(app, screening())
    assert [t["title"] for t in app.do("suggestion_effect", id=sid)["takes"]] == ["Essay"]
    app.do(gone, id=essay)
    assert app.do("suggestion_effect", id=sid)["takes"] == []


# 23 Dec, the audit: a holiday, a birthday or an event marked free "clashes with Lecture" and "takes the time planned
# for Essay", though accepted it blocks nothing: what it would block is asked as the plan asks it.
def from_calendar(app: App, fields: dict[str, Any], calendar: str = "Clubs", command: str = "add") -> int:
    app.conn.execute("INSERT INTO sources (user_id, kind, name, config) VALUES (1, 'ics', ?, '{}')", [calendar])
    source = app.table("sources")[-1]["id"]
    app.conn.execute(
        "INSERT INTO raw_inputs (source_id, external_id, received_utc, content_hash, content) "
        "VALUES (?, 'x', '2026-10-01T00:00Z', 'h', '')",
        [source],
    )
    raw = app.table("raw_inputs")[-1]["id"]
    proposals = [Proposed(command, fields, fixed=True)]
    suggest(app.conn, load_settings(app.conn, 1), app.now_utc, 1, raw, proposals, False, calendar)
    return app.table("suggestions")[-1]["id"]


def busy_monday(app: App) -> None:
    app.do("add", title="Lecture", when="fixed", start="2026-10-19T10:00", end="2026-10-19T11:00")
    app.do("add", title="Essay", due="2026-10-19T23:00", duration_min=600, preset="Assignment")
    replan(app.conn, app.now_utc)


DAY = {"title": "Indigenous Peoples Day", "preset": "Event", "start": "2026-10-19T00:00", "end": "2026-10-20T00:00"}
FAIR = {"title": "Career fair", "preset": "Event", "start": "2026-10-19T09:30", "end": "2026-10-19T17:00"}


@pytest.mark.parametrize(
    "fields",
    [
        DAY | {"blocks_time": False},
        DAY,  # a whole day named in a mail: accepting it makes it one that blocks nothing
        FAIR | {"free": True},
        FAIR | {"title": "Reminder: career fair tickets due"},
    ],
    ids=["all day", "all day, not said", "free", "a reminder"],
)
def test_an_event_that_blocks_nothing_clashes_with_and_takes_nothing(app: App, fields: dict[str, Any]) -> None:
    busy_monday(app)
    out = app.do("suggestion_effect", id=from_calendar(app, fields))
    assert out == {"event": True, "clashes": [], "takes": [], "later": []}


def test_nor_does_one_on_a_calendar_whose_events_dont_count(app: App) -> None:
    busy_monday(app)
    app.do("settings_set", key="busy", value=app.do("settings")["busy"] | {"calendars": {"Practice slots": False}})
    assert app.do("suggestion_effect", id=from_calendar(app, FAIR, "Practice slots"))["clashes"] == []
    assert app.do("suggestion_effect", id=from_calendar(app, FAIR))["clashes"]


def test_one_that_blocks_time_still_says_what_it_changes(app: App) -> None:
    busy_monday(app)
    out = app.do("suggestion_effect", id=from_calendar(app, FAIR))
    assert [c["title"] for c in out["clashes"]] == ["Lecture"] and {t["title"] for t in out["takes"]} == {"Essay"}


def test_marked_free_but_counted_by_your_setting_it_takes_time(app: App) -> None:
    busy_monday(app)
    app.do("settings_set", key="busy", value=app.do("settings")["busy"] | {"count_free": True})
    out = app.do("suggestion_effect", id=from_calendar(app, FAIR | {"free": True}))
    assert out["clashes"] and out["takes"]


def test_a_new_time_for_an_event_that_blocks_nothing_blocks_nothing(app: App) -> None:
    busy_monday(app)
    fair = app.do("add", title="Career fair", when="fixed", start="2026-10-20T09:30", end="2026-10-20T17:00",
                  blocks_time=False)["item"]["id"]  # fmt: skip
    move = {"id": fair, "start": "2026-10-19T09:30", "end": "2026-10-19T17:00"}
    asked = from_calendar(app, move, command="edit")
    assert app.do("suggestion_effect", id=asked) == {"event": True, "clashes": [], "takes": [], "later": []}
    app.do("edit", id=fair, blocks_time=True)
    assert app.do("suggestion_effect", id=asked)["clashes"]
