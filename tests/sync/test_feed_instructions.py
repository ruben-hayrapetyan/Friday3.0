"""A calendar link's assignments bring their instructions along (Canvas's feed has them as text, and as the web page's
part in X-ALT-DESC): how much work they are is counted, for whoever has only the feed, and the text isn't kept (change
7, 24 Dec; the user: "On this computer only … Nothing new is sent")."""

import logging
from pathlib import Path
from typing import Any

import pytest

from friday.commands.fetching import sync as read_links
from friday.core import db
from friday.integrations.sync import TRANSPORTS
from friday.planner.store import load_settings
from friday.server import jobs
from friday.server.events import Hub
from tests.commands.helpers import App, new_app
from tests.ingest.fakes import FakeClient
from tests.integrations.contract import World
from tests.integrations.fake_canvas import HARNESS, SITE, FakeCanvas
from tests.integrations.test_canvas_instructions import THE_SET
from tests.integrations.test_canvas_instructions import read as read_canvas
from tests.integrations.test_instructions_stay_here import MARK, places

LINK = f"https://{SITE}/feeds/calendars/user_abc123.ics"
TEXT = f"The {MARK} sails at dawn.\\n\\nDo problems 1–8 and 12 of section 4.2\\; read pp. 188–201. 20 points."
SIZE, LENGTH, USUAL = {"problems": 9, "pages": 14}, 180, 120


DUE, AN_HOUR_ON = "20261023T035900Z", "20261023T045900Z"


def event(title: str, *lines: str, uid: str = "event-assignment-951001", ends: str = DUE) -> str:
    said = "\r\n".join((f"UID:{uid}", f"DTSTART:{DUE}", f"DTEND:{ends}", f"SUMMARY:{title}", *lines))
    return f"BEGIN:VEVENT\r\n{said}\r\nEND:VEVENT\r\n"


def feed(*events: str) -> str:
    inside = "".join(events)
    return f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Instructure//Canvas Calendar//EN\r\n{inside}END:VCALENDAR\r\n"


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)
    app.do("source_add", name="Canvas", url=LINK)
    return app


def read(app: App, text: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The link read as the server does it, half an hour on."""
    app.now_utc += 30
    monkeypatch.setattr(jobs, "sync", lambda conn, now, user, **_: read_links(conn, now, user, fetch=lambda url: text))
    jobs.sync_sources(app.conn, app.now_utc, load_settings(app.conn), Hub(), None, tmp_path / "backups", 1)


def accept_all(app: App) -> None:
    for s in app.do("inbox")["suggestions"]:
        app.do("suggestion_accept", id=s["id"])


def lengths(app: App) -> dict[str, tuple[int, Any]]:
    return {i["title"]: (i["duration_min"], (i["estimate"] or {}).get("size"))
            for i in (app.do("item", id=r["id"])["item"] for r in app.table("items"))}  # fmt: skip


HTML = "X-ALT-DESC;FMTTYPE=text/html:<p>Do <s>problems 1–30</s> problems 1–8 and 12.</p><p>Read pp. 188–201.</p>"


@pytest.mark.parametrize("lines", [(f"DESCRIPTION:{TEXT}",), (HTML,), ("DESCRIPTION:problems 1–40", HTML)],
                         ids=["its text", "its web page", "both"])  # fmt: skip
def test_a_feeds_assignment_is_as_long_as_its_instructions_say(
    app: App, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, lines: tuple[str, ...]
) -> None:
    read(app, feed(event("Problem set 5 [CS 2110]", *lines)), monkeypatch, tmp_path)
    (waiting,) = app.do("inbox")["suggestions"]
    assert waiting["guess_min"] == LENGTH
    accept_all(app)
    ((title, got),) = lengths(app).items()
    assert "Problem set 5" in title and got == (LENGTH, SIZE)


def test_changed_there_its_decided_again_and_a_length_of_yours_isnt(
    app: App, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def both(text: str) -> str:
        return feed(event("Problem set 5", f"DESCRIPTION:{text}"),
                    event("Problem set 6", f"DESCRIPTION:{text}", uid="event-assignment-951002"))  # fmt: skip

    read(app, both(TEXT), monkeypatch, tmp_path)
    accept_all(app)
    mine = next(i["id"] for i in app.table("items") if i["title"] == "Problem set 6")
    app.do("edit", id=mine, duration_min=45)
    read(app, both("Do problems 1–20."), monkeypatch, tmp_path)
    accept_all(app)
    assert lengths(app)["Problem set 5"] == (300, {"problems": 20})
    assert app.do("item", id=mine)["item"]["duration_min"] == 45
    read(app, both("Posted on the course website."), monkeypatch, tmp_path)
    assert lengths(app)["Problem set 5"] == (USUAL, None)


def test_canvas_connected_after_its_link_keeps_the_lengths_the_link_gave(
    app: App, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The API takes over the link's assignments (C107), and what was counted from their descriptions with them; a
    change there is heard from then on."""
    read(app, feed(event("Problem set 5", f"DESCRIPTION:{TEXT}")), monkeypatch, tmp_path)
    accept_all(app)
    fake = FakeCanvas(HARNESS.token)
    monkeypatch.setitem(TRANSPORTS, "canvas", fake.transport)
    key = fake.add("Problem set 5", "2026-10-22", assignment=951001, instructions=THE_SET)
    canvas = World(HARNESS, app, fake)
    canvas.connect()
    read_canvas(canvas)
    assert lengths(app) == {"Problem set 5": (LENGTH, SIZE)}
    assert not [c for c in app.table("command_log") if c["command"] == "edit" and "duration_min" in c["input"]]
    fake.rewrite(key, "<p>Do problems 1–4.</p>")
    read_canvas(canvas, 61)
    assert lengths(app) == {"Problem set 5": (60, {"problems": 4})}


def test_only_a_to_dos_length_comes_from_it(app: App, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A lecture is as long as it's held, an exam's words don't say how long to prepare, a quiz's questions are answered
    there and then, and a repeat's description is about all of it."""
    said = f"DESCRIPTION:{TEXT}"
    lecture = event("CS 2110 Lecture", said, uid="lecture", ends=AN_HOUR_ON)
    exam = event("CS 2110 Exam 1", said, uid="exam", ends=AN_HOUR_ON)
    quiz = event("Quiz 3", "DESCRIPTION:Read pp. 1–20. It has 10 questions.", uid="quiz")
    weekly = event("Problem set", said, "RRULE:FREQ=WEEKLY;COUNT=3", uid="weekly")
    read(app, feed(lecture, exam, quiz, weekly), monkeypatch, tmp_path)
    accept_all(app)
    read(app, feed(lecture, exam, quiz, weekly), monkeypatch, tmp_path)
    sizes = {title: size for title, (_, size) in lengths(app).items() if size}
    assert sizes == {"Quiz 3": {"pages": 20}}
    assert lengths(app)["CS 2110 Lecture"][0] in (None, 60)
    assert not [c for c in app.table("command_log") if c["command"] == "edit"]


def test_a_feeds_instructions_are_kept_nowhere(
    app: App, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="friday")  # its own level: a server started by an earlier test set it
    text = feed(event("Problem set 5", f"DESCRIPTION:{TEXT}", f"X-ALT-DESC;FMTTYPE=text/html:<p>{MARK}</p>"),
                event("Review session", f"DESCRIPTION:{TEXT}", uid="event-7", ends=AN_HOUR_ON))  # fmt: skip
    ai = FakeClient({"events": []})
    read_links(app.conn, app.now_utc, fetch=lambda url: text, client=ai)
    assert ai.calls, "the AI that sorts events was asked nothing, so nothing was shown"
    assert places(app, tmp_path, caplog, ai.calls) == [], "while they wait in the Inbox"
    accept_all(app)
    assert places(app, tmp_path, caplog, ai.calls) == []


def as_before(app: App, text: str) -> None:
    """The link's events kept as a Friday before today kept them: with their whole text."""
    from friday.ingest import ics

    for part in ics.Calendar.from_ical(text).walk("VEVENT"):
        app.conn.execute("UPDATE raw_inputs SET content = ?, counted = NULL WHERE external_id = ?",
                         [part.to_ical().decode(), str(part["UID"])])  # fmt: skip


def test_text_an_earlier_friday_kept_goes_at_the_next_reading_and_nothing_is_asked_again(
    app: App, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """That of what's no longer in the link too, which nothing reads again. (What SQLite held stays in its file's empty
    space till that's written over, as with all that's deleted: only what's kept is looked at here.)"""
    due, over = event("Problem set 5", f"DESCRIPTION:{TEXT}"), event("Lab 1", f"DESCRIPTION:{TEXT}", uid="lab-1")
    read(app, feed(due, over), monkeypatch, tmp_path)
    accept_all(app)
    app.conn.execute("UPDATE items SET duration_units = 8, friday_estimate_units = 8, estimate_detail = NULL")
    as_before(app, feed(due, over))
    assert "table raw_inputs" in places(app, tmp_path, caplog, [])
    read(app, feed(due), monkeypatch, tmp_path)
    assert [p for p in places(app, tmp_path, caplog, []) if not p.startswith("file friday.db")] == []
    asked = [s["command"] for s in app.do("inbox")["suggestions"]]
    assert asked == ["drop"], "only whether Lab 1, gone from the link, goes from your plan"
    assert lengths(app)["Problem set 5"] == (LENGTH, SIZE)


def test_text_kept_of_a_link_switched_off_goes_with_the_update(tmp_path: Path) -> None:
    """Nothing reads it again, so nothing else would take it away. A link still read keeps its own till it's read: by
    it Friday knows each event as the one it had."""
    app, texts = new_app(tmp_path), {}
    for name in ("On", "Off"):
        app.do("source_add", name=name, url=LINK.replace("user_", name))
        texts[LINK.replace("user_", name)] = feed(event(f"Essay {name}", f"DESCRIPTION:{TEXT}", uid=name))
    read_links(app.conn, app.now_utc, fetch=lambda url: texts[url])
    for text in texts.values():
        as_before(app, text)
    app.conn.execute("UPDATE sources SET enabled = 0 WHERE name = 'Off'")
    app.conn.execute("DROP INDEX raw_inputs_counted")
    app.conn.execute("ALTER TABLE raw_inputs DROP COLUMN counted")
    app.conn.execute("DELETE FROM schema_migrations WHERE name LIKE '%_work_counted_in_instructions.sql'")
    app.conn.close()
    conn = db.connect(tmp_path / "friday.db")
    kept = {
        r["external_id"]: MARK in r["content"] for r in db.rows(conn, "SELECT external_id, content FROM raw_inputs")
    }
    assert kept == {"On": True, "Off": False}
