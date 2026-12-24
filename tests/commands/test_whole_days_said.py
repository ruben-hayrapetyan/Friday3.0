"""A whole-day event in a list that says only when it starts (24 Dec, the audit: a holiday was "Fri 12am" in the weekly
review's Coming up, in Settings' Repeating and in the Inbox's repeating events): its date alone, with no time to say. A
timed one that starts at midnight keeps its time: midnight alone doesn't make a whole day."""

import json
from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 October 2026


def event(app: App, title: str, start: str, end: str, **more: object) -> None:
    app.do("add", title=title, when="fixed", start=start, end=end, **more)


def test_the_weeks_coming_up(app: App) -> None:
    event(app, "Fair", "2026-10-29T00:00", "2026-10-30T00:00")
    event(app, "Trip", "2026-10-30T00:00", "2026-11-02T00:00")
    event(app, "Night train", "2026-10-28T00:00", "2026-10-28T05:00")
    event(app, "Seminar", "2026-10-28T14:00", "2026-10-28T15:00")
    coming = {c["title"]: c["when"] for c in app.do("week_review")["coming"]}
    assert coming == {"Fair": "2026-10-29", "Trip": "2026-10-30", "Night train": "2026-10-28T00:00",
                      "Seminar": "2026-10-28T14:00"}  # fmt: skip


def test_a_repeats_next_time(app: App) -> None:
    event(app, "Birthday", "2026-10-30T00:00", "2026-10-31T00:00", every="year")
    event(app, "Backup", "2026-10-21T00:00", "2026-10-21T01:00", every="week")
    app.do("add", title="Read", duration_min=30, every="day")
    app.do("materialize")
    rows = {r["title"]: r["next"] for r in app.do("series_list")}
    assert rows["Birthday"] == "2026-10-30" and rows["Backup"] == "2026-10-21T00:00"
    assert len(rows["Read"]) == len("2026-10-20T04:00")  # a to-do's own, as before


def test_a_repeating_event_found_in_a_calendar(app: App) -> None:
    source = app.conn.execute("INSERT INTO sources (user_id, kind, name) VALUES (1, 'gcal', 'Home')").lastrowid
    found = {
        "whole": {"title": "Birthday", "start": "2026-10-30T00:00", "end": "2026-10-31T00:00", "blocks_time": False},
        "timed": {"title": "Night shift", "start": "2026-10-23T00:00", "end": "2026-10-23T06:00"},
    }
    for batch, read in found.items():
        raw = app.conn.execute(
            "INSERT INTO raw_inputs (user_id, source_id, external_id, received_utc, content_hash, content, status) "
            "VALUES (1, ?, ?, '2026-10-19T12:00Z', ?, '{}', 'extracted')",
            [source, f"{batch}_1", batch],
        ).lastrowid
        app.conn.execute(
            "INSERT INTO suggestions (user_id, raw_input_id, batch, command, input, quotes, created_utc) "
            "VALUES (1, ?, ?, 'add', ?, '{}', '2026-10-19T12:00Z')",
            [raw, f"repeat:{batch}", json.dumps(read)],
        )
    first = {r["title"]: r["first"] for r in app.do("calendar_repeats")}
    assert first == {"Birthday": "2026-10-30", "Night shift": "2026-10-23T00:00"}
