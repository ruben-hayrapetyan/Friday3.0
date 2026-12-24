"""Answers in the Inbox do what they say: what you set on the card is kept, one bad suggestion doesn't refuse a whole
syllabus, and nothing finished is undone (23 Dec, the audit)."""

from pathlib import Path
from typing import Any

import pytest

from friday.commands.fetching import sync
from friday.core.items import FieldError
from tests.commands.helpers import App, new_app
from tests.ingest.fakes import FakeClient


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def read(app: App, *items: dict[str, Any], syllabus: bool = False, name: str = "mail") -> None:
    """A document read by a stand-in AI that found these, each time quoted from it."""
    found = [
        {"preset": "Assignment", "confidence": 0.9, "quotes": {k: i[k] for k in ("due", "start", "end") if k in i}} | i
        for i in items
    ]
    app.do("document_add", name=name, content=f"{name}: {items}")
    sync(app.conn, app.now_utc, client=FakeClient({"is_syllabus": syllabus, "items": found}))


def waiting(app: App) -> dict[str, dict[str, Any]]:
    return {s["input"].get("title") or s["title"]: s for s in app.do("inbox")["suggestions"]}


def item(app: App, title: str) -> dict[str, Any]:
    return app.do("item", id=next(i for i in app.table("items") if i["title"] == title)["id"])["item"]


def test_the_kind_and_tag_you_set_on_an_update_are_kept(app: App) -> None:
    app.do("area_add", name="MATH 1920")
    app.do("add", title="PS 9")
    read(app, {"title": "PS 9", "due": "2026-10-26T23:59"})
    (asked,) = app.do("inbox")["suggestions"]
    assert asked["duplicate_of"] or asked["command"] == "edit"  # the card's button is Update it
    app.do("suggestion_accept", id=asked["id"], edits={"preset": "Reading", "area": "MATH 1920"})
    changed = item(app, "PS 9")
    assert (changed["preset"], changed["area"], changed["due"]) == ("Reading", "MATH 1920", "2026-10-26T23:59")


def test_what_the_reading_guessed_of_it_is_still_not_put_on_yours(app: App) -> None:
    # only what you typed: a reading's own guess of a kind or a repeat never changes the one you have
    app.do("add", title="PS 9", preset="Reading")
    read(app, {"title": "PS 9", "due": "2026-10-26T23:59", "preset": "Assignment"})
    (asked,) = app.do("inbox")["suggestions"]
    app.do("suggestion_accept", id=asked["id"])
    assert item(app, "PS 9")["preset"] == "Reading"


GOOD = {"title": "PS1", "due": "2026-10-23T17:00"}
BAD = {"title": "CS section", "preset": "Class", "start": "2026-10-22T15:00", "end": "2026-10-22T14:00"}


def batch(app: App) -> str:
    return app.do("inbox")["suggestions"][0]["batch"]


def test_accept_all_takes_the_good_ones_and_names_the_one_it_couldnt(app: App) -> None:
    read(app, GOOD, BAD, {"title": "PS2", "due": "2026-10-30T17:00"}, syllabus=True)
    said = app.do("batch_accept", batch=batch(app))["message"]
    assert said.startswith("Accepted 2") and "CS section" in said and "_utc" not in said
    assert sorted(i["title"] for i in app.do("items")) == ["PS1", "PS2"]
    assert list(waiting(app)) == ["CS section"]  # still there to put right


def test_accept_all_undone_puts_them_all_back(app: App) -> None:
    read(app, GOOD, BAD, syllabus=True)
    these = batch(app)
    app.do("batch_accept", batch=these)
    app.do("undo", command_id=app.results[-1].command_id)
    assert app.do("items") == [] and set(waiting(app)) == {"PS1", "CS section"}


def test_accept_all_with_none_good_says_why(app: App) -> None:
    read(app, BAD, syllabus=True)
    with pytest.raises(FieldError, match="CS section"):
        app.do("batch_accept", batch=batch(app))
    assert list(waiting(app)) == ["CS section"]


# read "due October 2", put on October 12: the date Friday itself doubts
DOUBTED = {"title": "Essay 2", "due": "2026-11-12T17:00", "quotes": {"due": "due November 2"}}


def test_accept_all_leaves_a_date_friday_doubts_for_you_to_look_at(app: App) -> None:
    """24 Dec: the card says "40% sure: the words don't say Thu, Nov 12", and Accept all took it unread."""
    read(app, GOOD, DOUBTED, syllabus=True)
    said = app.do("batch_accept", batch=batch(app))
    assert said["message"] == "Accepted 1; Essay 2 waits for you: the words don't say Thu, Nov 12"
    assert list(waiting(app)) == ["Essay 2"] and said["waiting"] == [waiting(app)["Essay 2"]["id"]]
    app.do("suggestion_accept", id=said["waiting"][0])  # looked at, it's yours to accept
    assert item(app, "Essay 2")["due"] == "2026-11-12T17:00"


def test_accept_all_with_only_doubted_dates_says_so(app: App) -> None:
    read(app, DOUBTED, syllabus=True)
    with pytest.raises(FieldError, match="Essay 2 waits for you: the words don't say"):
        app.do("batch_accept", batch=batch(app))
    assert list(waiting(app)) == ["Essay 2"]


def test_accept_all_given_the_date_has_no_doubt_left(app: App) -> None:
    read(app, DOUBTED, syllabus=True)
    app.do("batch_accept", batch=batch(app), edits={"due": "2026-11-02T17:00"})
    assert item(app, "Essay 2")["due"] == "2026-11-02T17:00"


HW5 = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Canvas//EN
BEGIN:VEVENT
UID:hw5
DTSTAMP:20261019T120000Z
SUMMARY:HW 5
DTSTART;VALUE=DATE:20261023
DTEND;VALUE=DATE:20261024
DESCRIPTION:Homework 5
URL:https://canvas.example.edu/courses/1/assignments/5
END:VEVENT
END:VCALENDAR
"""
EMPTY = "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Canvas//EN\nEND:VCALENDAR\n"


def gone_from_its_feed(app: App) -> dict[str, Any]:
    """HW 5, accepted from a course feed that then stops listing it, so the Inbox asks to drop it."""
    app.do("source_add", name="Canvas", url="https://example.edu/feed.ics")
    sync(app.conn, app.now_utc, fetch=lambda url: HW5)
    (asked,) = app.do("inbox")["suggestions"]
    app.do("suggestion_accept", id=asked["id"])
    app.do("sync_now")
    sync(app.conn, app.now_utc + 1, fetch=lambda url: EMPTY)
    (drop,) = app.do("inbox")["suggestions"]
    assert drop["command"] == "drop"
    return drop


def test_a_finished_one_is_no_longer_asked_about(app: App) -> None:
    gone_from_its_feed(app)
    app.do("done", id=item(app, "HW 5")["id"])
    app.do("sync_now")
    sync(app.conn, app.now_utc + 2, fetch=lambda url: EMPTY)
    assert app.do("inbox")["suggestions"] == [] and item(app, "HW 5")["status"] == "done"


def test_dropping_it_from_a_card_still_open_leaves_it_done(app: App) -> None:
    drop = gone_from_its_feed(app)
    app.do("done", id=item(app, "HW 5")["id"])
    app.do("suggestion_accept", id=drop["id"])
    assert item(app, "HW 5")["status"] == "done"
