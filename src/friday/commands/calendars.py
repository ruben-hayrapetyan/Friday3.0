"""Google calendars in Settings (M12b): every calendar the last sync saw in each of your Google accounts,
alphabetized, each switched on or off and read as one kind or per event. The choice lives in `sources`; `gcal.read`
in friday.toml only picks the first ones. The Mac's calendars (`commands/mac.py`) are switched the same way, with
`mac`."""

import json
import re
from typing import Any

from friday.api.commands import CalendarSetInput, Changed
from friday.api.types import Empty
from friday.api.views import GoogleCalendarOut
from friday.commands import copies
from friday.commands.mail import leave_unread
from friday.commands.registry import Ctx, command, query
from friday.core import linux_app
from friday.core.calendars import nearest_pigment
from friday.core.db import joined, one, rows
from friday.core.items import FieldError
from friday.core.time import format_local, format_utc, parse_utc, to_local
from friday.planner.store import event_links, kv_get
from friday.sync.google_auth import LEGACY


def natural(name: str) -> list[Any]:
    """ "2. To-Do" before "10. Later", ignoring case."""
    return [(0, int(part), "") if part.isdecimal() else (1, 0, part.lower()) for part in re.split(r"(\d+)", name)]


@query("google_calendars")
def google_calendars(ctx: Ctx, inp: Empty) -> list[GoogleCalendarOut]:
    """Your Google calendars as of the last sync, alphabetized, with whether each is read and how, and the account
    it's read through."""
    out = []
    for c in kv_get(ctx.conn, "google_calendars", [], ctx.user_id):
        source = source_of(ctx, c["id"])
        config = json.loads(source["config"]) if source else {}
        synced = source and source["last_sync_utc"]
        out.append(
            GoogleCalendarOut(
                id=c["id"],
                name=c.get("source_name", c["name"]),
                primary=c["primary"],
                on=bool(source and source["enabled"]),
                kind=config.get("kind") or "auto",
                trusted=bool(source and source["trusted"]),
                last_sync=format_local(to_local(parse_utc(synced), ctx.tz)) if synced else None,
                error=source["last_error"] if source else None,
                writable=c.get("writable", False),
                editable=editable(config, c),
                account=c.get("account") or None,
                color=nearest_pigment(c.get("color")),
            )
        )
    return sorted(out, key=lambda c: natural(c.name))


@command("calendar_set", affects_plan=True)
def calendar_set(ctx: Ctx, inp: CalendarSetInput) -> Changed:
    """Read a Google calendar (or, with `mac`, one of the Mac's) or stop, as one kind or per event, trusted or
    through the inbox."""
    kind = "mac" if inp.mac else "gcal"
    listed = {c["id"]: c for c in kv_get(ctx.conn, "mac_calendars" if inp.mac else "google_calendars", [], ctx.user_id)}
    gone = source_of(ctx, inp.id, kind) if inp.id not in listed else None
    if inp.id not in listed and not (gone and inp.on is False and (inp.kind, inp.trusted, inp.editable) == (None,) * 3):
        mac = "on this computer" if linux_app.is_linux_app() else "on the Mac (as the Mac app last saw them)"
        raise FieldError("id", f"no such calendar {mac if inp.mac else 'in your Google account (as of the last sync)'}")
    if gone is not None:  # read once, gone since (12 Dec: "Gmail can't be read: No longer on your Mac"): it can stop
        config = leave_show(ctx, gone, json.loads(gone["config"]))
        config = put_away(ctx, gone["id"], config) if gone["enabled"] else config
        config["went_away"] = ctx.actor == "job"  # by itself: read again once it's back (fetching.returned_calendars)
        ctx.db.update("sources", {"id": gone["id"]}, {"enabled": 0, "config": json.dumps(config)})
        forget_unanswered(ctx, gone["id"])
        where = linux_app.computer_words("on your Mac") if inp.mac else "in your Google account"
        return Changed(message=f"Stopped reading {gone['name']}: it's no longer {where}")
    if inp.kind not in (None, "auto") and inp.kind not in ctx.settings["presets"]:
        raise FieldError("kind", f"no kind called {inp.kind}")
    name = listed[inp.id].get("source_name", listed[inp.id]["name"])
    source = source_of(ctx, inp.id, kind)
    if source is None:
        config = json.dumps({"calendar": inp.id})
        source_id = ctx.db.insert("sources", {"kind": kind, "name": name, "config": config, "enabled": 0})
        source = ctx.db.fetch("sources", {"id": source_id})
        assert source is not None
    changes: dict[str, Any] = {}
    if inp.on is not None:
        changes["enabled"] = int(inp.on)
    if inp.trusted is not None:
        changes["trusted"] = int(inp.trusted)
    if inp.editable is not None:
        if inp.editable and not listed[inp.id].get("writable", False):
            owner = linux_app.computer_words("The Mac") if inp.mac else "Google"
            raise FieldError("editable", f"{owner} doesn't let you change this calendar's events")
        config = json.loads(changes.get("config") or source["config"])
        changes["config"] = json.dumps(config | {"editable": inp.editable})
    if inp.kind is not None:
        kind = None if inp.kind == "auto" else inp.kind
        changes["config"] = json.dumps(json.loads(changes.get("config") or source["config"]) | {"kind": kind})
    if inp.on is False or (inp.on and not source["enabled"]):
        config = json.loads(changes.get("config") or source["config"])
        config.pop("went_away", None)
        if inp.on:
            changes["config"] = json.dumps(back_on_show(ctx, source, bring_back(ctx, config)))
        else:
            changes["config"] = json.dumps(put_away(ctx, source["id"], leave_show(ctx, source, config)))
    ctx.db.update("sources", {"id": source["id"]}, changes)
    if inp.on is not None or inp.kind is not None:
        forget_unanswered(ctx, source["id"])
        ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "sync_now"}, {"value": json.dumps(ctx.now_text)})
    return Changed(
        message=f"Reading {name}" if inp.on else f"Stopped reading {name}" if inp.on is False else f"Saved {name}"
    )


def read_as_undone(ctx: Ctx, changes: list[dict[str, Any]]) -> None:
    """Switching a calendar on undone: what has come in from it since goes too, as when you switch it off (23 Dec, the
    audit)."""
    for c in changes:
        if c["table"] != "sources" or c["op"] != "update":
            continue
        source = ctx.db.fetch("sources", c["key"])
        if source is None or source["enabled"] or not c["after"]["enabled"] or source["kind"] not in ("gcal", "mac"):
            continue
        config = json.dumps(put_away(ctx, source["id"], json.loads(source["config"])))
        ctx.db.update("sources", {"id": source["id"]}, {"config": config})
        forget_unanswered(ctx, source["id"])


def editable(config: dict[str, Any], listed: dict[str, Any]) -> bool:
    """Whether Friday saves changes back to a calendar: as you said, else whenever Google lets you write to it."""
    if not listed.get("writable", False):
        return False
    return bool(config.get("editable", True))


def source_of(ctx: Ctx, calendar_id: str, kind: str = "gcal") -> dict[str, Any] | None:
    return one(
        ctx.conn,
        "SELECT * FROM sources WHERE user_id = ? AND kind = ? AND json_extract(config, '$.calendar') = ? ORDER BY id",
        [ctx.user_id, kind, calendar_id],
    )


def let_go(ctx: Ctx, account: str, remaining: list[str]) -> None:
    """After an account is removed: a calendar only it had leaves the list and stops being read, what it suggested
    that you haven't answered withdrawn (as when you switch one off; what you accepted stays), and is read again if
    the account comes back. One another account has too is read through that one. Its mail stops the same way. All of it
    at once: a calendar a sync brought in between the list read here and written back was lost (25 Dec)."""
    with joined(ctx.conn):
        kept = []
        for c in kv_get(ctx.conn, "google_calendars", [], ctx.user_id):
            others = [a for a in c.get("accounts", []) if a != account and a in remaining]
            if c.get("account", LEGACY) != account:
                kept.append(c)
            elif others:
                kept.append(c | {"account": others[0], "accounts": others})
            elif (source := source_of(ctx, c["id"])) is not None and source["enabled"]:
                config = json.loads(source["config"]) | {"account_removed": True}
                ctx.db.update("sources", {"id": source["id"]}, {"enabled": 0, "config": json.dumps(config)})
                forget_unanswered(ctx, source["id"])
        ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "google_calendars"}, {"value": json.dumps(kept)})
        for source in rows(ctx.conn, "SELECT * FROM sources WHERE user_id = ? AND kind = 'gmail'", [ctx.user_id]):
            config = json.loads(source["config"])
            if config.get("account", LEGACY) == account and source["enabled"]:
                changes = {"enabled": 0, "config": json.dumps(config | {"account_removed": True})}
                ctx.db.update("sources", {"id": source["id"]}, changes)
                leave_unread(ctx, source["id"])


def reread_calendars(ctx: Ctx) -> None:
    """Every calendar read again on the next sync, which is now, as when one changes kind. Calendar links too, as
    all-day events are read from them the same way (15 Nov)."""
    for source in ctx.conn.execute(
        "SELECT id FROM sources WHERE user_id = ? AND kind IN ('gcal', 'mac', 'ics')", [ctx.user_id]
    ):
        forget_unanswered(ctx, source[0])
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "sync_now"}, {"value": json.dumps(ctx.now_text)})


def put_away(ctx: Ctx, source_id: int, config: dict[str, Any]) -> dict[str, Any]:
    """A calendar you stop reading leaves your calendar and planning: its events from now on are put away and its
    repeats paused, and which is kept in its config so switching it back on brings them back. Switching off one
    that's already off puts away what's still out. One another calendar Friday reads has too stays, read from that one
    (23 Dec, the audit: the Mac's copy of a Google calendar switched off took every event of it away for good), and
    its repeat goes on (24 Dec, the audit: it was listed as switched off while its new weeks kept coming in)."""
    linked = [item_id for item_id, link in event_links(ctx.conn, ctx.user_id).items() if link.source_id == source_id]
    marks = ", ".join("?" * len(linked)) or "NULL"
    items = [
        r["id"]
        for r in rows(
            ctx.conn,
            f"SELECT id FROM items WHERE id IN ({marks}) AND when_kind = 'fixed' AND status = 'todo' AND end_utc > ?",
            [*linked, format_utc(ctx.now_utc)],
        )
    ]
    its_repeats = running(ctx, linked)
    stay = [i for i in items if kept_elsewhere(ctx, i, source_id)]
    items = [i for i in items if i not in stay]
    series = sorted(its_repeats - running(ctx, stay))
    for item_id in items:
        ctx.db.update("items", {"id": item_id}, {"status": "dropped"})
    for series_id in series:
        ctx.db.update("series", {"id": series_id}, {"active": 0})
    away = config.get("put_away") or {}
    return config | {"put_away": {"items": away.get("items", []) + items, "series": away.get("series", []) + series}}


def running(ctx: Ctx, items: list[int]) -> set[int]:
    """The repeats these events are times of, those that aren't paused."""
    marks = ", ".join("?" * len(items)) or "NULL"
    of = f"SELECT id FROM series WHERE active = 1 AND id IN (SELECT series_id FROM items WHERE id IN ({marks}))"
    return {r["id"] for r in rows(ctx.conn, of, items)}


def kept_elsewhere(ctx: Ctx, item_id: int, source_id: int) -> bool:
    """An event of a calendar switched off that another one Friday reads has too: that one's from now on, its repeat
    too, and read there again next, for what it says differently."""
    copy = copies.other_copy(ctx.conn, item_id, besides=source_id)
    if copy is None:
        return False
    copies.tie(ctx.conn, item_id, copy["raw_input_id"], copies.writer(ctx))
    if copy["batch"] != copies.calendars_repeat(ctx.conn, item_id):
        copies.join_repeat(ctx, item_id, copy["batch"])
    ctx.db.update("raw_inputs", {"id": copy["raw_input_id"]}, {"content_hash": ""})
    return True


def leave_show(ctx: Ctx, source: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Off means off (21 Dec, the user: "when i do show for my 'family' calendars, it didn't show"): a hidden calendar
    switched off leaves Show, as Friday no longer has its events to show, unless another calendar of that name is still
    read. Kept as hidden in its config, so switching it back on hides it again (`back_on_show`)."""
    look = ctx.settings["calendar_look"]
    if source["name"] not in look.toolbar or read_namesake(ctx, source):
        return config
    set_toolbar(ctx, [n for n in look.toolbar if n != source["name"]])
    return config | {"hidden": True}


def back_on_show(ctx: Ctx, source: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """A calendar hidden when it was switched off: on again, hidden again, its Show button back."""
    if not config.pop("hidden", False):
        return config
    toolbar = ctx.settings["calendar_look"].toolbar
    if source["name"] not in toolbar:
        set_toolbar(ctx, [*toolbar, source["name"]])
    return config


def read_namesake(ctx: Ctx, source: dict[str, Any]) -> bool:
    return (
        one(
            ctx.conn,
            "SELECT 1 FROM sources WHERE user_id = ? AND name = ? AND id != ? AND enabled = 1 "
            "AND kind IN ('gcal', 'mac', 'ics')",
            [ctx.user_id, source["name"], source["id"]],
        )
        is not None
    )


def set_toolbar(ctx: Ctx, toolbar: list[str]) -> None:
    from friday.commands.settings import write_setting  # noqa: PLC0415 (settings imports this module)
    from friday.core.settings import to_json  # noqa: PLC0415

    write_setting(ctx, "calendar_look", to_json("calendar_look", ctx.settings["calendar_look"]) | {"toolbar": toolbar})


def bring_back(ctx: Ctx, config: dict[str, Any]) -> dict[str, Any]:
    """What `put_away` put away and nothing else has touched since: back on your calendar, the repeats running."""
    away = config.pop("put_away", None) or {}
    for item_id in away.get("items", []):
        if (found := ctx.db.fetch("items", {"id": item_id})) and found["status"] == "dropped":
            ctx.db.update("items", {"id": item_id}, {"status": "todo"})
    for series_id in away.get("series", []):
        if ctx.db.fetch("series", {"id": series_id}):
            ctx.db.update("series", {"id": series_id}, {"active": 1})
    return config


def forget_unanswered(ctx: Ctx, source_id: int) -> None:
    """Withdraw what it suggested that you haven't answered, and mark it unread, so the next sync suggests it again
    (the new way, or once it is back on). What you accepted or rejected stays."""
    for s in ctx.conn.execute(
        "SELECT s.id FROM suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id WHERE r.source_id = ? "
        "AND s.status = 'pending'",
        [source_id],
    ).fetchall():
        ctx.db.update("suggestions", {"id": s[0]}, {"status": "superseded"})
    for r in ctx.conn.execute(
        "SELECT id FROM raw_inputs r WHERE source_id = ? AND NOT EXISTS (SELECT 1 FROM suggestions s WHERE "
        "s.raw_input_id = r.id AND s.status IN ('accepted', 'rejected'))",
        [source_id],
    ).fetchall():
        ctx.db.update("raw_inputs", {"id": r[0]}, {"content_hash": ""})  # seen as changed: suggested afresh
