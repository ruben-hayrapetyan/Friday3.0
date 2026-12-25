"""Which calendar each of your events is on, said to your other devices, and which device sends a change to one (25 Dec,
change 1). A phone's page can't see your calendars: the device that has them says what they are and what's on them
(`tell`), and the others show it, plan by it and queue what you change (planner/elsewhere.py). A change is addressed to
one device, the one that has the calendar, so two computers on one Google account don't both make your event."""

import json
import sqlite3
from typing import Any

from friday.commands.calendars import editable
from friday.commands.writer import Writer
from friday.core import numbers
from friday.core.db import one, rows
from friday.core.numbers import in_order
from friday.planner.elsewhere import CALENDARS_OF, by_id, places
from friday.planner.hidden import CALENDAR_KINDS
from friday.planner.store import kv_get, kv_set, links_here

LISTS = {"gcal": "google_calendars", "mac": "mac_calendars"}
ANYONES = 0  # `event_writes.device` of a delete for whichever device has the event: none is known to here
# A write this device sends (`event_writes w`): its own to send, or of a Friday that's the only one
SENT_HERE = "(w.device IS NULL OR w.device = (SELECT CAST(value AS INTEGER) FROM among WHERE name = 'number'))"
# The write that makes an event on a calendar (`event_writes w`): a change to one that's there names none. Told by that
# and not by the times it was queued and tied at, which can be two devices' clocks.
MAKES_IT = "(w.op = 'save' AND w.calendar_id > '')"


def queue(db: Writer, item_id: int, op: str, now_text: str, calendar: str | None = None,
          rule: str | None = None, device: int | None = None) -> None:  # fmt: skip
    """A change to an event's calendar, for the device that has it to send: the write job, or the Mac app. It's after
    those known of here, also where the clock of the device they were made on is ahead of this one's."""
    if numbers.device(db.conn) is not None:
        known = "SELECT max(queued_utc) AS at FROM event_writes WHERE user_id = ?"
        now_text = max(now_text, (one(db.conn, known, [db.user_id]) or {}).get("at") or "")
    row = {"item_id": item_id, "op": op, "calendar_id": calendar, "rule": rule, "queued_utc": now_text}
    whose = sender(db.conn, db.user_id, item_id, calendar) if device is None else device
    db.insert("event_writes", row | {"device": whose})


def sender(conn: sqlite3.Connection, user_id: int, item_id: int, calendar: str | None) -> int | None:
    """The device that has the event's calendar, or the one it's to be made on: this one where it has it itself."""
    if (mine := numbers.device(conn)) is None:
        return None
    if item_id in links_here(conn, user_id):
        return mine
    at = places(conn, user_id, item_id).get(item_id)
    if at is not None and at.calendar is not None:
        return at.calendar.device
    sent = f"SELECT device FROM event_writes w WHERE item_id = ? ORDER BY {in_order('w')}"
    if not calendar and (before := rows(conn, sent, [item_id])):
        return before[-1]["device"] or mine  # it's making the event, or has, and hasn't said so yet
    here = {c["id"] for key in LISTS.values() for c in kv_get(conn, key, [], user_id) or []}
    other = by_id(conn, user_id).get(calendar or "")
    return other.device if other is not None and calendar not in here else mine


def own_to_send(conn: sqlite3.Connection, device: int) -> None:
    """What waited here before this Friday was one of several is its own to send still."""
    conn.execute("UPDATE event_writes SET device = ? WHERE device IS NULL", [device])


def tell(conn: sqlite3.Connection, user_id: int = 1) -> None:
    """What this device's calendars are and what's on them, for the others: written where it isn't so yet."""
    mine = numbers.device(conn)
    sources = {
        r["id"]: r | {"config": json.loads(r["config"])}
        for r in rows(
            conn,
            f"SELECT id, kind, name, config, enabled FROM sources WHERE user_id = ? AND kind IN "
            f"({', '.join('?' * len(CALENDAR_KINDS))}) ORDER BY id",
            [user_id, *CALENDAR_KINDS],
        )
    }
    known = kv_get(conn, CALENDARS_OF, {}, user_id) or {}
    listed = calendars_here(conn, user_id, sources)
    if listed != known.get(str(mine), []):
        kv_set(conn, CALENDARS_OF, known | {str(mine): listed}, user_id)
    was = {r["item_id"]: r for r in rows(conn, "SELECT * FROM event_places WHERE device = ?", [mine])}
    now = events_here(conn, user_id, sources)
    for item_id in was.keys() - now.keys():
        conn.execute("DELETE FROM event_places WHERE item_id = ? AND device = ?", [item_id, mine])
    for item_id, at in now.items():
        row = {"user_id": user_id, "item_id": item_id, "device": mine, **at}
        if was.get(item_id) != row:
            conn.execute(f"INSERT OR REPLACE INTO event_places ({', '.join(row)}) VALUES "
                         f"({', '.join('?' * len(row))})", list(row.values()))  # fmt: skip


def its_id(source: dict[str, Any]) -> str:
    """A calendar by the id it has where it's from; a link has none but its number here."""
    return str(source["config"].get("calendar") or f"{source['kind']}:{source['id']}")


def calendars_here(conn: sqlite3.Connection, user_id: int, sources: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    """Every calendar this device knows of, read or not, as `elsewhere.Listed` has them."""
    said = {(kind, c["id"]): c for kind, key in LISTS.items() for c in kv_get(conn, key, [], user_id) or []}
    read = {(s["kind"], its_id(s)): s for s in sources.values()}
    out = []
    for kind, cid in sorted(said.keys() | read.keys()):
        c, source = said.get((kind, cid), {}), read.get((kind, cid), {})
        config = source.get("config", {})
        out.append({
            "id": cid, "name": source.get("name") or c.get("source_name") or c.get("name"), "kind": kind,
            "on": bool(source.get("enabled")), "hidden": bool(config.get("hidden")),
            "writable": bool(c.get("writable")), "saves": editable(config, c), "color": c.get("color"),
            "account": c.get("account"), "accounts": sorted(c.get("accounts") or []), "type": c.get("type"),
        })  # fmt: skip
    return out


def events_here(
    conn: sqlite3.Connection, user_id: int, sources: dict[int, dict[str, Any]]
) -> dict[int, dict[str, Any]]:
    """Each event this device has on a calendar: the latest suggestion accepted for it says where, as
    `store.event_links` and `hidden.event_calendars` read it, and those set aside as the same one say where else."""
    found = rows(
        conn,
        "SELECT s.item_id, s.duplicate_of, s.status, r.source_id, r.external_id, "
        "json_extract(CASE WHEN json_valid(r.content) THEN r.content END, '$.has') AS has "
        "FROM suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id "
        "JOIN items i ON i.id = CASE s.status WHEN 'accepted' THEN s.item_id ELSE s.duplicate_of END "
        "WHERE s.user_id = ? AND s.status IN ('accepted', 'superseded') AND i.when_kind = 'fixed' "
        f"AND r.source_id IN ({', '.join('?' * len(sources))}) ORDER BY s.id",
        [user_id, *sources],
    )
    on: dict[int, dict[str, Any]] = {}
    also: dict[int, set[str]] = {}
    for r in found:
        source = sources[r["source_id"]]
        if r["status"] == "superseded":
            also.setdefault(r["duplicate_of"], set()).add(its_id(source))
            continue
        on[r["item_id"]] = {"calendar": its_id(source), "event_id": r["external_id"], "has": r["has"]}
    made = {r["item_id"] for r in rows(conn, f"SELECT DISTINCT item_id FROM event_writes w WHERE {MAKES_IT}")}
    nowhere = {"calendar": None, "event_id": None, "has": None}
    return {
        k: {
            **on.get(k, nowhere),
            "also": json.dumps(sorted(also.get(k, ()))),
            "ours": int(k in made and k in on),
        }
        for k in on.keys() | also.keys()
    }
