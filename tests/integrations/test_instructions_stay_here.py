"""An assignment's instructions stay where they are: Friday counts the work in them and keeps the count, never the text
(change 7, 24 Dec, the user's choice: "On this computer only … Nothing new is sent"). A sentence no one else would say
is put in them, and looked for everywhere it could have gone: the database, every answer Friday gives (what the page,
the phone and an assistant connected to it are told), its files, its log, and what an AI is asked."""

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from friday.commands.all import REGISTRY
from friday.commands.fetching import sync as read_feeds
from friday.commands.rating import rate_upcoming
from friday.ingest import llm
from friday.integrations import sync
from tests.commands.helpers import App, new_app
from tests.ingest.fakes import FakeClient
from tests.integrations.contract import World
from tests.integrations.fake_canvas import HARNESS, FakeCanvas
from tests.integrations.test_canvas_instructions import failing, read

MARK = "marmalade submarine"
SECRET = f"<p>The {MARK} sails at dawn.</p><p>Do problems 1–8 and read pp. 1–10 about the {MARK}.</p>"


def places(app: App, folder: Path, log: pytest.LogCaptureFixture, asked: list[Any]) -> list[str]:
    """Everywhere the marked words are."""
    found = []
    for (table,) in app.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        if MARK in str([tuple(r) for r in app.conn.execute(f'SELECT * FROM "{table}"')]).lower():
            found.append(f"table {table}")
    ids = [i["id"] for i in app.table("items")]
    answered = 0
    for name, spec in REGISTRY.items():
        if spec.mutates:
            continue
        for payload in ({}, *({"id": i} for i in ids)):
            try:
                said = app.full(name, payload=payload)
            except Exception:  # noqa: S112 (it needs more than that to be asked)
                continue
            answered += 1
            if MARK in said.model_dump_json().lower():
                found.append(f"{name}'s answer")
    assert answered > 40, "the queries weren't asked"
    app.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    found += [f"file {f.name}" for f in folder.rglob("*") if f.is_file() and MARK.encode() in f.read_bytes().lower()]
    found += [f"log of {r.name}" for r in log.records if MARK in (r.getMessage() + str(r.exc_text or "")).lower()]
    if MARK in json.dumps(asked, default=str).lower():
        found.append("what the AI was asked")
    return found


@pytest.fixture
def ai(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    """The AI you chose, asked for anything it's asked for."""
    fake = FakeClient({"events": [], "ratings": [], "suggestions": []})
    monkeypatch.setattr(llm, "client", lambda settings=None: fake)
    return fake


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    fake = FakeCanvas(HARNESS.token)
    monkeypatch.setitem(sync.TRANSPORTS, "canvas", fake.transport)
    return World(HARNESS, new_app(tmp_path), fake)


def test_the_search_finds_what_is_kept(world: World, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """The tests below say something only if it does."""
    caplog.set_level(logging.DEBUG, logger="friday")  # its own level: a server started by an earlier test set it
    world.app.do("add", title="Homework", notes=SECRET)
    logging.getLogger("friday.sync").debug("read %s", SECRET)
    found = places(world.app, tmp_path, caplog, [{"system": SECRET}])
    assert {"table items", "items's answer", "item's answer", "file friday.db", "log of friday.sync",
            "what the AI was asked"} <= set(found)  # fmt: skip


def test_canvass_instructions_are_counted_and_kept_nowhere(
    world: World, ai: FakeClient, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="friday")  # its own level: a server started by an earlier test set it
    app = world.app
    app.do("add", title="Meet Sam", start="2026-10-21T15:00", end="2026-10-21T16:00")
    for n, kind in enumerate(("assignment", "quiz", "discussion_topic")):
        world.fake.add(f"Homework {n}", "2026-10-22", kind=kind, instructions=SECRET)
    world.connect("inbox_first")
    read(world)
    assert places(app, tmp_path, caplog, ai.calls) == [], "while they wait in the Inbox"
    for s in app.table("suggestions"):
        app.do("suggestion_accept", id=s["id"])
    for key in world.fake.items:
        world.fake.rewrite(key, SECRET.replace("1–8", "1–9"))
    read(world, 70)
    rate_upcoming(app.conn, app.now_utc, client=ai)
    read_feeds(app.conn, app.now_utc, client=ai)
    app.do("replan")
    app.do("done", id=world.item("Homework 0")["id"], actual_min=90)
    sizes = {i["title"]: json.loads(i["estimate_detail"]).get("size") for i in app.table("items") if i["due_utc"]}
    assert sizes == {"Homework 0": {"problems": 9, "pages": 10}, "Homework 1": {"pages": 10},
                     "Homework 2": {"problems": 9, "pages": 10}}  # fmt: skip
    assert ai.calls, "the AI was asked nothing, so nothing was shown"
    assert places(app, tmp_path, caplog, ai.calls) == []


def test_an_error_while_theyre_read_doesnt_say_them(
    world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """What went wrong is logged by its name alone: an error's words, and what it was about, may quote the text."""
    from friday.commands import sizes

    def broken(html: str, title: str, quiz: bool) -> dict[str, float]:
        raise ValueError(f"can't count {html}")

    caplog.set_level(logging.DEBUG, logger="friday")  # its own level: a server started by an earlier test set it
    monkeypatch.setattr(sizes, "work_in", broken)
    world.fake.add("Homework 1", "2026-10-22", instructions=SECRET)
    world.connect()
    read(world)
    assert "ValueError" in caplog.text
    assert places(world.app, tmp_path, caplog, []) == []
    before = len(world.fake.asked())
    for _ in range(5):
        read(world, 60)
    assert len(world.fake.asked()) == before, "asked for again and again"


def test_an_answer_that_isnt_canvass_isnt_said_either(
    world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import httpx

    caplog.set_level(logging.DEBUG, logger="friday")  # its own level: a server started by an earlier test set it
    failing(world, lambda request: httpx.Response(200, content=SECRET.encode()), monkeypatch)
    world.fake.add("Homework 1", "2026-10-22", instructions=SECRET)
    world.connect()
    read(world)
    assert places(world.app, tmp_path, caplog, []) == []
