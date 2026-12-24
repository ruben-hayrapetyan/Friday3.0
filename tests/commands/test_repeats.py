"""Making something you have repeat: an event or a task, from its own date and time, kept as the first time."""

import json
from pathlib import Path

import pytest

from friday.core.items import FieldError
from tests.commands.helpers import App, new_app


def test_an_event_you_have_can_be_made_to_repeat_and_stays_the_first_time(tmp_path: Path) -> None:
    # 26 Oct: Salsa added on Friday couldn't be made to repeat, by Claude or in its drawer.
    app = new_app(tmp_path)
    salsa = app.do("add", title="Salsa", when="fixed", start="2026-10-23T18:15", end="2026-10-23T19:30")["item"]["id"]
    out = app.do("repeat", id=salsa, every="week")
    fridays = sorted((i["start_utc"], i["id"]) for i in app.table("items") if i["title"] == "Salsa")
    assert fridays[0] == ("2026-10-23T22:15Z", salsa)  # this Friday is still the one you made
    assert [s for s, _ in fridays[1:4]] == ["2026-10-30T22:15Z", "2026-11-06T23:15Z", "2026-11-13T23:15Z"]  # 6:15pm
    assert len({s for s, _ in fridays}) == len(fridays) and out["occurrences"] >= 10
    with pytest.raises(FieldError, match="repeats already"):
        app.do("repeat", id=salsa, every="week")


def test_a_task_made_to_repeat_keeps_its_due_each_week(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    task = app.do("add", title="Weekly reflection", duration_min=30, due="2026-10-23T17:00")["item"]["id"]
    app.do("log", id=task, start="2026-10-19T08:00", end="2026-10-19T08:15")
    app.do("repeat", id=task, every="week")
    dues = sorted((i["due_utc"], i["id"]) for i in app.table("items") if i["title"] == "Weekly reflection")
    assert dues[0] == ("2026-10-23T21:00Z", task) and dues[1][0] == "2026-10-30T21:00Z"
    assert next(i for i in app.do("items") if i["id"] == task)["done_min"] == 15  # what you'd done stays with it


def test_a_repeating_calendar_event_no_longer_waiting_is_said_so(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    with pytest.raises(FieldError, match="isn't waiting any more"):
        app.do("repeats_import", repeats=[{"batch": "repeat:gone"}])
    with pytest.raises(FieldError, match="isn't waiting any more"):
        app.do("repeats_leave_out", batch="repeat:gone")


def test_no_tag_picked_for_a_repeating_event_is_kept_and_one_left_alone_goes_under_its_course(tmp_path: Path) -> None:
    """23 Dec, the audit: "No tag" picked as a class was brought in came in under its course's tag all the same."""
    app = new_app(tmp_path)
    app.do("area_add", name="MATH 1910")
    source = app.conn.execute("INSERT INTO sources (user_id, kind, name) VALUES (1, 'gcal', 'School')").lastrowid
    for batch, title, day in (("a", "MATH 1910 Lecture", "20"), ("b", "MATH 1910 Discussion", "21")):
        raw = app.conn.execute(
            "INSERT INTO raw_inputs (user_id, source_id, external_id, received_utc, content_hash, content, status) "
            "VALUES (1, ?, ?, '2026-10-19T12:00Z', ?, '{}', 'extracted')",
            [source, f"{batch}_1", batch],
        ).lastrowid
        read = {"title": title, "preset": "Class", "start": f"2026-10-{day}T12:20", "end": f"2026-10-{day}T13:10"}
        app.conn.execute(
            "INSERT INTO suggestions (user_id, raw_input_id, batch, command, input, quotes, created_utc) "
            "VALUES (1, ?, ?, 'add', ?, '{}', '2026-10-19T12:00Z')",
            [raw, f"repeat:{batch}", json.dumps(read)],
        )
    app.do("repeats_import", repeats=[{"batch": "repeat:a", "area": ""}, {"batch": "repeat:b"}])
    tags = {a["id"]: a["name"] for a in app.table("areas")}
    assert {i["title"]: tags.get(i["area_id"]) for i in app.table("items")} == {
        "MATH 1910 Lecture": None,
        "MATH 1910 Discussion": "MATH 1910",
    }


def lecture_read(app: App, source: int, day: str) -> int:
    """One more week of a class that repeats, as a reading of its calendar suggests it; gives its suggestion."""
    raw = app.conn.execute(
        "INSERT INTO raw_inputs (user_id, source_id, external_id, received_utc, content_hash, content, status) "
        "VALUES (1, ?, ?, '2026-10-19T12:00Z', ?, '{}', 'extracted')",
        [source, f"a_{day}", day],
    ).lastrowid
    read = {"title": "MATH 1910 Lecture", "preset": "Class", "start": f"{day}T12:20", "end": f"{day}T13:10"}
    return int(app.conn.execute(
        "INSERT INTO suggestions (user_id, raw_input_id, batch, command, input, quotes, created_utc) "
        "VALUES (1, ?, 'repeat:a', 'add', ?, '{}', '2026-10-19T12:00Z')",
        [raw, json.dumps(read)],
    ).lastrowid or 0)  # fmt: skip


@pytest.mark.parametrize("picked", ["as it came in", "later, in Settings"])
def test_no_tag_lasts_for_the_weeks_that_come_in_later(tmp_path: Path, picked: str) -> None:
    """24 Dec, the audit: each new week of a class with "No tag" picked came in under its course's tag again."""
    app = new_app(tmp_path)
    app.do("area_add", name="MATH 1910")
    source = int(app.conn.execute(
        "INSERT INTO sources (user_id, kind, name) VALUES (1, 'gcal', 'School')").lastrowid or 0)  # fmt: skip
    lecture_read(app, source, "2026-10-20")
    at_first = {"area": ""} if picked == "as it came in" else {}
    app.do("repeats_import", repeats=[{"batch": "repeat:a", **at_first}])
    if picked != "as it came in":
        app.do("series_edit", id=1, area=None)
    app.do("suggestion_accept", id=lecture_read(app, source, "2026-10-27"))
    assert [i["area_id"] for i in app.table("items")] == [None, None]


def test_a_repeat_nobody_picked_a_tag_for_still_takes_its_courses(tmp_path: Path) -> None:
    """Its tag was made only after the class was read: the next weeks go under it, as nobody said otherwise."""
    app = new_app(tmp_path)
    source = int(app.conn.execute(
        "INSERT INTO sources (user_id, kind, name) VALUES (1, 'gcal', 'School')").lastrowid or 0)  # fmt: skip
    lecture_read(app, source, "2026-10-20")
    app.do("repeats_import", repeats=[{"batch": "repeat:a"}])
    app.do("area_add", name="MATH 1910")
    app.do("suggestion_accept", id=lecture_read(app, source, "2026-10-27"))
    assert [i["area_id"] for i in app.table("items")] == [None, app.table("areas")[-1]["id"]]
