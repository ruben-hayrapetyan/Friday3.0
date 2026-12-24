"""Writes recorded for undo (commands/writer.py): a row already gone, a row that isn't there to change, and an undo
refused after something no command made changed the row."""

import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from friday.commands import calendars
from friday.commands.connecting import data_file
from friday.commands.writer import Writer
from friday.core.db import connect
from friday.core.items import FieldError
from friday.planner.store import kv_get, kv_set
from friday.sync import google_auth
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def test_deleting_a_row_already_gone_records_nothing(app: App) -> None:
    db = Writer(app.conn, 1)
    db.delete("items", {"id": 99})
    assert db.changes == []


def test_changing_a_row_that_isnt_there_is_an_error(app: App) -> None:
    with pytest.raises(ValueError, match="items {'id': 99} doesn't exist"):
        Writer(app.conn, 1).update("items", {"id": 99}, {"title": "x"})


def test_an_undo_after_a_change_no_command_made_says_only_that_it_changed(app: App) -> None:
    added = app.full("add", payload={"title": "Essay", "duration_min": 60}, provisional=False)
    app.conn.execute("UPDATE items SET title = 'Essay (from the calendar)'")
    with pytest.raises(FieldError, match=r"changed since$"):
        app.do("undo", command_id=added.command_id)


# 25 Dec, the whole check on debian: a Google account removed while a sync listed the calendars, and "Something went
# wrong inside Friday (IntegrityError)". Its command isn't logged: nothing held the database from its look to its write


class Meanwhile:
    """Another part of Friday, on its own connection, that writes the moment it's let: done at once where nothing holds
    the database, else once what holds it is through."""

    def __init__(self, app: App, write: Callable[[sqlite3.Connection], None]):
        self.path, self.write = data_file(app.conn), write
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.begun = False

    def run(self) -> None:
        conn = connect(self.path)
        try:
            self.write(conn)
        finally:
            conn.close()

    def now(self) -> None:
        if not self.begun:
            self.begun = True
            self.thread.start()
            self.thread.join(0.5)

    def over(self) -> None:
        self.thread.join(20)
        assert self.begun and not self.thread.is_alive()


def test_a_row_another_part_makes_between_the_look_and_the_write_is_changed_not_made_twice(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    sync = Meanwhile(app, lambda conn: kv_set(conn, "google_calendars", ["from the sync"]))
    look = Writer.fetch

    def looked(self: Writer, table: str, key: dict[str, Any]) -> dict[str, Any] | None:
        found = look(self, table, key)
        sync.now()
        return found

    monkeypatch.setattr(Writer, "fetch", looked)
    Writer(app.conn, 1).upsert("kv", {"user_id": 1, "key": "google_calendars"}, {"value": '["from you"]'})
    sync.over()
    assert kv_get(app.conn, "google_calendars", None) in (["from you"], ["from the sync"])


def test_a_row_made_where_a_transaction_is_open_stays_part_of_it(app: App) -> None:
    app.conn.execute("BEGIN IMMEDIATE")
    Writer(app.conn, 1).upsert("kv", {"user_id": 1, "key": "mine"}, {"value": "1"})
    app.conn.execute("ROLLBACK")
    assert kv_get(app.conn, "mine", None) is None


def test_a_calendar_that_comes_in_while_an_account_is_removed_stays(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = data_file(app.conn).parent
    for account in ("me@gmail.com", "b@x.edu"):
        google_auth.rewrite(folder, lambda found, saved, a=account: saved | {a: {"token": a, "scopes": []}})
    mine, other = ({"id": a, "name": a, "account": a, "accounts": [a]} for a in ("me@gmail.com", "b@x.edu"))
    kv_set(app.conn, "google_calendars", [mine])
    sync = Meanwhile(app, lambda conn: kv_set(conn, "google_calendars", [other]))
    read = calendars.kv_get

    def reads(conn: sqlite3.Connection, key: str, *rest: Any) -> Any:
        found = read(conn, key, *rest)
        if key == "google_calendars":
            sync.now()
        return found

    monkeypatch.setattr(calendars, "kv_get", reads)
    app.do("google_remove", account="me@gmail.com")
    sync.over()
    assert [c["id"] for c in kv_get(app.conn, "google_calendars", [])] == ["b@x.edu"]


# In words a person knows (23 Dec, the audit: "items {'id': 4} changed since; undo C11 (edit) first": the app shows no
# such numbers, and nobody knows a row).


def refused(app: App, command_id: int | None) -> str:
    with pytest.raises(FieldError) as said:
        app.do("undo", command_id=command_id)
    return str(said.value).removeprefix("command_id: ")


def test_what_was_changed_and_how_is_said_in_words(app: App) -> None:
    essay = app.do("add", title="Essay", duration_min=60)["item"]["id"]
    added = app.results[-1].command_id
    app.do("edit", id=essay, title="Essay draft")
    assert refused(app, added) == "That can't be undone any more: Essay draft was edited since. Undo that first"
    app.do("done", id=essay)
    assert "Essay draft was marked done since" in refused(app, added)


def test_a_to_do_app_that_changed_it_is_named(app: App) -> None:
    """24 Dec, the audit: "Essay was changed in your calendar since", of a to-do ticked off in Todoist."""
    app.conn.execute("INSERT INTO sources (user_id, kind, name, config) VALUES (1, 'todoist', 'Todoist 2', '{}')")
    essay = app.do("add", title="Essay", duration_min=60)["item"]["id"]
    edited = app.full("edit", payload={"id": essay, "title": "Essay draft"}, provisional=False).command_id
    app.actor = "sync:Todoist 2"
    app.do("done", id=essay)
    app.actor = "you"
    assert refused(app, edited) == "That can't be undone any more: Essay draft was marked done in Todoist 2 since"


@pytest.mark.parametrize("kind", ["gcal", "mac", "ics"])
def test_and_a_calendar_is_your_calendar(app: App, kind: str) -> None:
    app.conn.execute("INSERT INTO sources (user_id, kind, name, config) VALUES (1, ?, 'School', '{}')", [kind])
    talk = app.do("add", title="Talk", when="fixed", start="2026-10-21T18:00", end="2026-10-21T19:00")["item"]["id"]
    edited = app.full("edit", payload={"id": talk, "location": "Room 2"}, provisional=False).command_id
    app.actor = "sync:School"
    app.do("edit", id=talk, start="2026-10-21T19:00", end="2026-10-21T20:00")
    app.actor = "you"
    assert refused(app, edited) == "That can't be undone any more: Talk was changed in your calendar since"


# What it belonged to is gone (24 Dec, the audit: "FOREIGN KEY constraint failed", and "try again", which never helps).


def test_a_step_doesnt_come_back_without_its_project(app: App) -> None:
    def did(name: str, **payload: Any) -> int:
        return app.full(name, payload=payload, provisional=False).command_id or 0

    project = did("add", title="Robot", preset="Project")
    step = did("add", title="Wiring", parent_id=app.table("items")[0]["id"], duration_min=60)
    undone = did("undo", command_id=step)
    did("undo", command_id=project)
    before = app.table("items")
    assert refused(app, undone) == "That can't be undone any more: the to-do it belongs to was removed since"
    assert app.table("items") == before  # nothing half done


def test_nor_a_lock_without_its_to_do(app: App) -> None:
    added = app.full("add", payload={"title": "Essay", "duration_min": 60}, provisional=False).command_id
    pin = app.do("pin", id=app.table("items")[0]["id"], start="2026-10-20T14:00")
    unlocked = app.full("unpin", payload={"id": app.table("items")[0]["id"]}, provisional=False).command_id
    assert pin and app.table("pins") == []
    app.do("undo", command_id=added)
    assert refused(app, unlocked) == "That can't be undone any more: the to-do it belongs to was removed since"


def test_nor_a_category_whose_name_is_taken_again(app: App) -> None:
    added = app.full("add", payload={"title": "Lab", "duration_min": 60, "area": "Physics"}, provisional=False)
    app.do("add", title="Pset", duration_min=60, area="Math")
    undone = app.full("undo", payload={"command_id": added.command_id}, provisional=False).command_id
    app.do("add", title="Reading", duration_min=60, area="Physics")
    said = refused(app, undone)
    assert said == "That can't be undone any more: something it belongs to was removed, or made again, since"


def test_the_command_line_and_an_assistant_are_told_its_number_too(app: App) -> None:
    essay = app.do("add", title="Essay", duration_min=60)["item"]["id"]
    added = app.results[-1].command_id
    later = app.full("edit", payload={"id": essay, "title": "Essay draft"}, provisional=False).command_id
    for actor in ("cli", "mcp:claude"):
        app.actor = actor
        assert refused(app, added).endswith(f"Essay draft was edited since: undo C{later} (edit) first")


@pytest.mark.parametrize("name", ["rule", "category", "repeat", "lock"])
def test_no_refusal_shows_the_database(app: App, name: str) -> None:
    if name == "rule":
        rules = [r["name"] for r in app.do("rules") if r["enabled"]]
        app.do("rule_set", name=rules[0], enabled=False)
        first = app.results[-1].command_id
        app.do("rule_set", name=rules[1], enabled=False)
    elif name == "category":
        area = app.do("add", title="One", duration_min=30, area="Physics") and app.table("areas")[0]["id"]
        app.do("area_edit", id=area, color="#112233")
        first = app.results[-1].command_id
        app.do("area_edit", id=area, color="#445566")
    elif name == "repeat":
        lab = app.do("series_add", title="Lab", every="day", duration_min=30)["id"]
        app.do("series_spacing", id=lab, days=2)
        first = app.results[-1].command_id
        app.do("series_spacing", id=lab, days=3)
    else:
        essay = app.do("add", title="Essay", duration_min=60)["item"]["id"]
        app.do("pin", id=essay, start="2026-10-20T10:00", end="2026-10-20T11:00")
        first = app.results[-1].command_id
        app.do("unpin", id=essay)
    said = refused(app, first)
    assert "since. Undo that first" in said
    assert not any(c in said for c in "{}'_") or "can't" in said and not any(c in said for c in "{}_")


# After an update (23 Dec, the audit: a version that adds a column made every change before it impossible to undo).


def test_a_change_from_before_a_column_was_added_is_undone(app: App) -> None:
    essay = app.do("add", title="Essay", duration_min=60)["item"]["id"]
    added = app.results[-1].command_id
    app.do("edit", id=essay, title="Essay draft")
    edited = app.results[-1].command_id
    app.conn.execute("ALTER TABLE items ADD COLUMN brand_new INTEGER NOT NULL DEFAULT 7")
    app.do("undo", command_id=edited)
    assert app.table("items")[0]["title"] == "Essay"
    app.do("undo", command_id=added)
    assert app.table("items") == []
    app.do("undo", command_id=app.results[-1].command_id)
    assert app.table("items")[0]["brand_new"] == 7


def test_a_later_change_to_the_new_column_alone_is_noticed(app: App) -> None:
    app.do("add", title="Essay", duration_min=60)
    added = app.results[-1].command_id
    app.conn.execute("ALTER TABLE items ADD COLUMN brand_new INTEGER")
    writer = Writer(app.conn, 1)
    writer.update("items", {"id": app.table("items")[0]["id"]}, {"brand_new": 3})
    app.conn.execute(
        "INSERT INTO command_log (at_utc, actor, command, input, result, undo) "
        "VALUES ('2026-10-19T13:00Z', 'you', 'edit', '{}', '{}', ?)",
        [writer.undo_data()],
    )
    assert "Essay was edited since" in refused(app, added)
