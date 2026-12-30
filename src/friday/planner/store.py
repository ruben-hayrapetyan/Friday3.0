"""Reads shared by the planner and the commands: settings, the plan generation, items. Writes live with commands."""

import json
import sqlite3
from dataclasses import dataclass
from typing import Any

from friday.core.db import one, rows
from friday.core.items import Item
from friday.core.rows import item_from_row
from friday.core.settings import DEFAULTS, WORK_TEMPLATES, known, stored_value
from friday.planner.elsewhere import Place, places


def load_settings(conn: sqlite3.Connection, user_id: int = 1) -> dict[str, Any]:
    """Every settings key: stored values over the defaults."""
    stored = rows(conn, "SELECT key, value FROM settings WHERE user_id = ?", [user_id])
    settings = DEFAULTS | {r["key"]: stored_value(r["key"], json.loads(r["value"])) for r in stored if known(r["key"])}
    if not settings["school"] and "templates" not in {r["key"] for r in stored}:
        settings = settings | {"templates": WORK_TEMPLATES}  # out of school, work's templates, not an essay's
    # the categories read "final" by whether you're in school (core/calendars.only_a_final)
    return settings | {"categories": settings["categories"].model_copy(update={"school": settings["school"]})}


def another_ai(conn: sqlite3.Connection, asked: Any, user_id: int = 1) -> bool:
    """Whether you've chosen another AI, or none, since the AI settings `asked` were read. A document or a list of
    events takes the AI up to minutes, one after another: with None chosen meanwhile, nothing more goes to it (24 Dec,
    the user's answer)."""
    return load_settings(conn, user_id)["llm"].provider != asked.provider


def last_command(conn: sqlite3.Connection, user_id: int = 1) -> int:
    """The number of the last thing done here (0: nothing yet)."""
    return int(conn.execute("SELECT coalesce(max(id), 0) FROM command_log WHERE user_id = ?", [user_id]).fetchone()[0])


def settings_version(conn: sqlite3.Connection, user_id: int = 1) -> int:
    found = one(conn, "SELECT max(version) AS v FROM settings WHERE user_id = ?", [user_id])
    return int(found["v"] or 0) if found else 0


def kv_get(conn: sqlite3.Connection, key: str, default: Any = None, user_id: int = 1) -> Any:
    found = one(conn, "SELECT value FROM kv WHERE user_id = ? AND key = ?", [user_id, key])
    return json.loads(found["value"]) if found else default


def kv_set(conn: sqlite3.Connection, key: str, value: Any, user_id: int = 1) -> None:
    conn.execute(
        "INSERT INTO kv (user_id, key, value) VALUES (?, ?, ?) ON CONFLICT (user_id, key) DO UPDATE SET value = "
        "excluded.value",
        [user_id, key, json.dumps(value)],
    )


def generation(conn: sqlite3.Connection, user_id: int = 1) -> int:
    return int(kv_get(conn, "generation", 0, user_id))


def load_item(conn: sqlite3.Connection, item_id: int, user_id: int = 1) -> Item | None:
    found = one(conn, "SELECT * FROM items WHERE id = ? AND user_id = ?", [item_id, user_id])
    return item_from_row(found) if found else None


def area_names(conn: sqlite3.Connection, user_id: int = 1) -> dict[int, str]:
    return {r["id"]: r["name"] for r in rows(conn, "SELECT id, name FROM areas WHERE user_id = ?", [user_id])}


def current_plan(conn: sqlite3.Connection, user_id: int = 1) -> dict[str, Any] | None:
    return one(conn, "SELECT * FROM plans WHERE user_id = ? AND status = 'current'", [user_id])


@dataclass(frozen=True)
class EventLink:
    """Where a calendar event in Friday came from: the source (a Google calendar, or one of the Mac's) and the event
    there."""

    source_id: int
    calendar: str  # the source's name
    calendar_id: str | None  # Google's id for the calendar, or EventKit's
    event_id: str
    kind: str = "gcal"  # "gcal" or "mac"
    elsewhere: Place | None = None  # on a calendar only another device of yours has (`source_id` 0: none here)


def event_links(conn: sqlite3.Connection, user_id: int = 1, item_id: int | None = None) -> dict[int, EventLink]:
    """Each event on a calendar, by item id, this device's own or another of yours; or only one's."""
    found = {
        k: EventLink(0, at.calendar.name, at.calendar.id, at.event_id, at.calendar.kind, at)
        for k, at in places(conn, user_id, item_id).items()
        if at.calendar is not None and at.calendar.kind in ("gcal", "mac") and at.event_id
    }
    return found | links_here(conn, user_id, item_id)


def event_link(conn: sqlite3.Connection, user_id: int, item_id: int) -> EventLink | None:
    return event_links(conn, user_id, item_id).get(item_id)


def link_here(conn: sqlite3.Connection, user_id: int, item_id: int) -> EventLink | None:
    return links_here(conn, user_id, item_id).get(item_id)


def links_here(conn: sqlite3.Connection, user_id: int = 1, item_id: int | None = None) -> dict[int, EventLink]:
    """Each event read from a calendar here, by item id: the latest suggestion that made or changed it says where. Or
    only one's."""
    found = rows(
        conn,
        "SELECT s.item_id, r.external_id, src.id AS source_id, src.name, src.kind, "
        "json_extract(src.config, '$.calendar') AS cal FROM suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id "
        "JOIN sources src ON src.id = r.source_id WHERE s.user_id = ? AND s.item_id IS NOT NULL "
        f"AND s.status = 'accepted' AND src.kind IN ('gcal', 'mac') {'AND s.item_id = ? ' if item_id else ''}"
        "ORDER BY s.id",
        [user_id, *([item_id] if item_id else [])],
    )
    return {r["item_id"]: EventLink(r["source_id"], r["name"], r["cal"], r["external_id"], r["kind"]) for r in found}
