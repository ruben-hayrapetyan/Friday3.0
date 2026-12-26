"""An event's copies on your calendars, and when it's gone (23 Dec, the audit: an event moved to another calendar,
declined and accepted again, deleted and restored, or on two calendars of which one was switched off, was dropped here
though you could still see it on your calendar).

Two rules answer all of them:

- One event here can have a copy on several calendars: the one it's read from (the suggestions accepted for it), and
  those set aside as what you had already. It's gone when no calendar Friday reads has a copy; until then, a copy that
  goes hands it to the next (`tie`), notes, name, prep and all.
- What left with its calendar (cancelled there, or the calendar switched off) comes back with it, as the same event
  (`leavers`, `returning`). What you deleted yourself stays deleted."""

import json
import re
import sqlite3
from collections.abc import Callable, Collection
from typing import Any

from friday.commands.registry import Ctx
from friday.core.db import one, rows
from friday.core.rows import item_from_row
from friday.planner.hidden import CALENDAR_KINDS, marks
from friday.planner.prep import same_course

Write = Callable[[int, dict[str, Any]], None]  # a suggestion's id and its new fields

KINDS = ", ".join(f"'{k}'" for k in CALENDAR_KINDS)
ON_CALENDARS = (
    f"suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id JOIN sources src ON src.id = r.source_id "
    f"AND src.kind IN ({KINDS})"
)


def is_calendar(conn: sqlite3.Connection, raw_id: int | None) -> bool:
    """Whether an input came from a calendar (Google's, the Mac's, a link), rather than mail or a document."""
    found = one(conn, "SELECT src.kind FROM raw_inputs r JOIN sources src ON src.id = r.source_id WHERE r.id = ?",
                [raw_id])  # fmt: skip
    return found is not None and found["kind"] in CALENDAR_KINDS


def other_copy(
    conn: sqlite3.Connection, item_id: int, besides: int = 0, gone: Collection[int] = ()
) -> dict[str, Any] | None:
    """A copy of the event still on a calendar Friday reads (not the source `besides`, nor an input that's `gone`): the
    suggestion that ties it to the event, with its input's id and its source. The one it's read from first, then a
    calendar before a link."""
    return one(
        conn,
        f"SELECT s.*, src.name, src.trusted FROM {ON_CALENDARS} WHERE src.enabled = 1 AND src.id != ? "
        f"AND r.status != 'ignored' AND r.id NOT IN ({marks(gone)}) AND s.command != 'drop' "
        "AND ((s.status = 'accepted' AND s.item_id = ?) OR (s.status = 'superseded' AND s.duplicate_of = ?)) "
        "ORDER BY s.status = 'accepted' DESC, src.kind = 'ics', s.id DESC LIMIT 1",
        [besides, *gone, item_id, item_id],
    )


def tie(conn: sqlite3.Connection, item_id: int, raw_id: int, write: Write) -> bool:
    """The event is read from the copy `raw_id` from now on: what was accepted for it from its calendars goes with it,
    and an accepted "it's gone" no longer stands. Whether it was one of a calendar's at all."""
    found = rows(
        conn,
        f"SELECT s.id, s.command, s.status, s.raw_input_id FROM {ON_CALENDARS} WHERE s.item_id = ? "
        "AND s.status = 'accepted' ORDER BY s.id",
        [item_id],
    )
    for s in found:
        if s["command"] == "drop":
            write(s["id"], {"status": "superseded"})
        elif s["raw_input_id"] != raw_id:
            write(s["id"], {"raw_input_id": raw_id})
    if not any(s["command"] != "drop" for s in found):
        return False
    for s in rows(conn, "SELECT id FROM suggestions WHERE raw_input_id = ? AND status = 'superseded' "
                        "AND duplicate_of = ?", [raw_id, item_id]):  # fmt: skip
        write(s["id"], {"duplicate_of": None})  # the event itself now, not a copy of what you have
    return True


def event_key(external_id: str) -> str:
    """An event's own id, and its occurrence's, without the calendar the Mac's copy of a Google one is under."""
    return re.sub(r"^[^:@]+:", "", external_id)


def of_event(conn: sqlite3.Connection, raw_id: int) -> dict[int, int]:
    """The items the same calendar event (by its id) made, or was found to be, read from another calendar: each with
    the latest suggestion that says so. And those another device of yours says it is (0: before any)."""
    mine = one(conn, "SELECT source_id, external_id FROM raw_inputs WHERE id = ?", [raw_id])
    if not mine or not mine["external_id"]:
        return {}
    key = event_key(mine["external_id"])
    found = rows(
        conn,
        f"SELECT CASE WHEN s.status = 'accepted' THEN s.item_id ELSE s.duplicate_of END AS item_id, max(s.id) AS last "
        f"FROM {ON_CALENDARS} WHERE r.source_id != ? AND (r.external_id = ? OR r.external_id LIKE ? ESCAPE '\\') "
        "AND s.command != 'drop' AND s.status IN ('accepted', 'superseded') GROUP BY 1",
        [mine["source_id"], key, "%:" + escaped(key)],
    )
    here = {r["item_id"]: r["last"] for r in found if r["item_id"]}
    return dict.fromkeys(said_to_be(conn, key), 0) | here


def made_from_yours(conn: sqlite3.Connection, item_id: int) -> bool:
    """Whether another device of yours put an event there anew that this one had on a calendar itself: as that device
    had it, which may be from before it heard what you changed here (26 Dec: its old name and time came back)."""
    return one(
        conn,
        f"SELECT 1 FROM event_writes w WHERE w.item_id = ? AND w.op = 'save' AND w.calendar_id > '' AND w.done_utc IS "
        "NOT NULL AND w.device <> (SELECT CAST(value AS INTEGER) FROM among WHERE name = 'number') AND EXISTS "
        f"(SELECT 1 FROM {ON_CALENDARS} WHERE s.item_id = w.item_id AND s.command = 'add' AND s.status = 'superseded' "
        "AND s.decided_utc IS NOT NULL)",
        [item_id],
    ) is not None  # fmt: skip


def said_to_be(conn: sqlite3.Connection, key: str) -> list[int]:
    """The items your other devices have that calendar event as (`event_key`): the one you have before one you
    deleted."""
    found = rows(
        conn,
        "SELECT p.item_id FROM event_places p JOIN items i ON i.id = p.item_id WHERE p.device <> (SELECT CAST(value AS "
        "INTEGER) FROM among WHERE name = 'number') AND p.calendar IS NOT NULL AND (p.event_id = ? OR p.event_id LIKE "
        "? ESCAPE '\\') ORDER BY i.status = 'todo' DESC, i.id",
        [key, "%:" + escaped(key)],
    )
    return [r["item_id"] for r in found]


def soon_one(conn: sqlite3.Connection, raw_id: int, user_id: int) -> set[int]:
    """The items another device of yours has a calendar event as, where this one has it as one of its own: each read it
    before it heard of the other's, and they're about to be one (places.made_there). Moved to another calendar just
    then, it's this one's own that is read from there (26 Dec: that was let go for the other's, and gone from both)."""
    mine = one(conn, "SELECT external_id FROM raw_inputs WHERE id = ?", [raw_id])
    if not mine or not mine["external_id"]:
        return set()
    key, left = event_key(mine["external_id"]), leavers(conn, user_id)
    theirs = set(said_to_be(conn, key))
    here = rows(
        conn,
        f"SELECT i.id, i.status FROM {ON_CALENDARS} JOIN items i ON i.id = s.item_id WHERE s.command = 'add' "
        "AND s.status IN ('accepted', 'superseded') AND (r.external_id = ? OR r.external_id LIKE ? ESCAPE '\\')",
        [key, "%:" + escaped(key)],
    )
    own = {r["id"] for r in here if r["status"] == "todo" or r["id"] in left} - theirs
    return theirs if own else set()


def let_go_of(conn: sqlite3.Connection, item_id: int, raw_id: int) -> None:
    """The event isn't read from this input any more, and whether it's gone isn't this one's to say."""
    conn.execute(
        "UPDATE suggestions SET status = 'superseded' WHERE item_id = ? AND raw_input_id = ? AND status = 'accepted'",
        [item_id, raw_id],
    )


def there_already(conn: sqlite3.Connection, raw_id: int, user_id: int) -> dict[str, Any] | None:
    """The event an input says that another device of yours has from the same calendar, or put there, and this one has
    from none now: one you have before one you deleted. Not one that left here with its calendar: it's back
    (`returning`)."""
    mine = one(conn, "SELECT external_id FROM raw_inputs WHERE id = ?", [raw_id])
    if not mine or not mine["external_id"]:
        return None
    left = leavers(conn, user_id) | soon_one(conn, raw_id, user_id)
    tied = f"SELECT 1 FROM {ON_CALENDARS} WHERE s.item_id = ? AND s.status = 'accepted' AND r.status != 'ignored'"
    for item_id in said_to_be(conn, event_key(mine["external_id"])):
        if item_id not in left and one(conn, tied, [item_id]) is None:
            return one(conn, "SELECT * FROM items WHERE id = ?", [item_id])
    return None


def back_on_it(conn: sqlite3.Connection, raw_id: int) -> None:
    """An event you opened again after it had gone from its calendar, there again now: it's read from it as before."""
    tied = f"SELECT s.item_id FROM {ON_CALENDARS} WHERE s.status = 'accepted' AND s.item_id IS NOT NULL"
    conn.execute(
        "UPDATE suggestions SET status = 'accepted' WHERE raw_input_id = ? AND status = 'superseded' "
        "AND command <> 'drop' AND item_id IN (SELECT id FROM items WHERE status = 'todo') "
        f"AND item_id NOT IN ({tied})",
        [raw_id],
    )


def escaped(text: str) -> str:
    """As LIKE takes it for itself: a Google time's id has a `_`."""
    return re.sub(r"([\\%_])", r"\\\1", text)


def calendars_repeat(conn: sqlite3.Connection, item_id: int) -> str | None:
    """The calendar's repeat an event is one time of, as its suggestions name it ("repeat:…"); None for any other."""
    found = one(
        conn,
        "SELECT s.external_id FROM items i JOIN series s ON s.id = i.series_id WHERE i.id = ?",
        [item_id],
    )
    return "repeat:" + found["external_id"].removeprefix("gcal:") if found and found["external_id"] else None


def leavers(conn: sqlite3.Connection, user_id: int) -> set[int]:
    """The items that left with their calendar and that you haven't touched since: dropped as gone from it, or put
    away with one switched off."""
    gone = rows(
        conn,
        f"SELECT DISTINCT s.item_id FROM {ON_CALENDARS} JOIN items i ON i.id = s.item_id WHERE s.user_id = ? "
        "AND s.command = 'drop' AND s.status = 'accepted' AND i.status = 'dropped' AND s.decided_utc >= i.updated_utc",
        [user_id],
    )
    away = put_away(conn, user_id, "items")
    still = rows(conn, f"SELECT id FROM items WHERE status = 'dropped' AND id IN ({marks(away)})", sorted(away))
    return {r["item_id"] for r in gone} | {r["id"] for r in still}


def put_away(conn: sqlite3.Connection, user_id: int, kept: str) -> set[int]:
    """The `items`, or the `series`, that went with the calendars that are switched off (calendars.put_away)."""
    found = rows(
        conn,
        f"SELECT config FROM sources WHERE user_id = ? AND kind IN ({KINDS}) AND json_extract(config, '$.put_away') "
        "IS NOT NULL",
        [user_id],
    )
    return {i for r in found for i in (json.loads(r["config"])["put_away"] or {}).get(kept, [])}


def left_from(conn: sqlite3.Connection, raw_id: int, left: Collection[int]) -> list[dict[str, Any]]:
    """What this very input had made, that left when it went from its calendar: the latest first."""
    found = rows(
        conn,
        "SELECT DISTINCT i.* FROM suggestions s JOIN items i ON i.id = s.item_id WHERE s.raw_input_id = ? "
        "AND s.status = 'accepted' ORDER BY s.id DESC",
        [raw_id],
    )
    return [i for i in found if i["id"] in left]


def left_with(ctx: Ctx, exam: dict[str, Any]) -> list[int]:
    """An exam's prep that went when it did and is still ahead: from the same input, made for it, or for its course
    (exams.linked_prep), as deleting an exam takes them."""
    found = rows(
        ctx.conn,
        "SELECT p.*, p.id IN (SELECT depends_on_id FROM dependencies WHERE item_id = ?) OR p.id IN (SELECT a.item_id "
        "FROM suggestions a JOIN suggestions b ON b.raw_input_id = a.raw_input_id WHERE b.item_id = ?) AS its "
        "FROM items p WHERE p.user_id = ? AND p.status = 'dropped' AND p.preset = 'Exam prep' AND p.updated_utc = ? "
        "AND p.due_utc > ?",
        [exam["id"], exam["id"], ctx.user_id, exam["updated_utc"], ctx.now_text],
    )
    event = item_from_row(exam)
    return [p["id"] for p in found if p.pop("its") or same_course(event, item_from_row(p))]


def come_back(ctx: Ctx, back: list[int], raw_id: int | None) -> None:
    """An event that left with its calendar, on a calendar again (`raw_id`): the same one, open again with the prep
    that went with it (`left_with`), and read from there. Not reopened as you would: nothing of it is written to the
    calendar."""
    for i in back:
        opened = {"status": "todo", "completed_utc": None, "updated_utc": ctx.now_text}
        ctx.db.update("items", {"id": i}, opened)
    read_from(ctx, back, raw_id)


def read_from(ctx: Ctx, back: list[int], raw_id: int | None) -> None:
    if raw_id is not None:  # on another device's calendar, that one ties it (commands/cards.py)
        for i in back:
            tie(ctx.conn, i, raw_id, writer(ctx))
    let_out(ctx, "items", back)


def let_out(ctx: Ctx, kept: str, ids: Collection[int]) -> bool:
    """No longer among what went with a calendar switched off (its config's `items`, or its `series`): switched on
    again, it doesn't bring back one you've deleted since. Whether any was."""
    out = False
    for source in rows(ctx.conn, f"SELECT id, config FROM sources WHERE user_id = ? AND kind IN ({KINDS})",
                       [ctx.user_id]):  # fmt: skip
        config = json.loads(source["config"] or "{}")
        away = config.get("put_away") or {}
        if set(away.get(kept, [])) & set(ids):
            config["put_away"] = away | {kept: [i for i in away[kept] if i not in ids]}
            ctx.db.update("sources", {"id": source["id"]}, {"config": json.dumps(config)})
            out = True
    return out


def writer(ctx: Ctx) -> Write:
    return lambda suggestion_id, fields: ctx.db.update("suggestions", {"id": suggestion_id}, fields)


def join_repeat(ctx: Ctx, item_id: int, batch: str | None) -> None:
    """The event is one time of the calendar's repeat it's read as now ("repeat:…"), or of none. A repeat that paused
    with its calendar runs again."""
    from friday.commands.series import attach_to_series  # noqa: PLC0415 (series imports the calendars' commands)

    now = batch if batch and batch.startswith("repeat:") else None
    before = calendars_repeat(ctx.conn, item_id)
    if now is None and before is not None:
        ctx.db.update("items", {"id": item_id}, NO_REPEAT)
    if now is None:
        return
    if now != before:
        attach_to_series(ctx, item_id, now)
    item = ctx.db.fetch("items", {"id": item_id})
    if item and item["series_id"] and let_out(ctx, "series", [item["series_id"]]):
        ctx.db.update("series", {"id": item["series_id"]}, {"active": 1})


NO_REPEAT: dict[str, Any] = {"series_id": None, "occurrence_date": None, "occurrence_n": None}
