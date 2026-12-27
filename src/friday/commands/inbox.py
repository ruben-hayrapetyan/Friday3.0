"""The inbox (DESIGN §22.1): sources, suggestions and what you decide about them. Accepting runs the suggested
`add` (or `edit`) as you, so it is logged and undoable like anything else. Fetching and extracting run in the job
loop (`commands/fetching.py`), never in a request.
"""

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from friday.api.commands import (
    AddInput,
    AskInput,
    BatchInput,
    BatchOut,
    Changed,
    DocumentInput,
    EditInput,
    ItemFields,
    ItemRef,
    RepeatInput,
    SeriesRef,
    SourceEditInput,
    SourceInput,
    SourceRemoveInput,
    SuggestionInput,
)
from friday.api.types import Empty
from friday.api.views import DocumentOut, InboxOut, SetAsideOut, SourceOut, SuggestionOut
from friday.commands import copies
from friday.commands.ai_command import AiCommand
from friday.commands.changed_there import marks_changed
from friday.commands.duplicates import RESTORED, returning, set_aside_waiting
from friday.commands.feeds import as_it_began, coming, follow
from friday.commands.fields import require_item
from friday.commands.items import add, drop, edit, find_item, guessed_minutes
from friday.commands.lastread import last_read
from friday.commands.registry import Ctx, command, query
from friday.commands.series import attach_to_series, imported_fields, load_series, repeat, series_stop
from friday.commands.sizes import kept
from friday.core.dates import day_words, moment_words
from friday.core.db import joined, one, rows
from friday.core.html_text import html_text, looks_like_html
from friday.core.items import FieldError, Item
from friday.core.recurrence import describe
from friday.core.textnorm import course_tag
from friday.core.time import clock_time, format_utc
from friday.ingest import extract, llm
from friday.integrations.links import LINKS
from friday.planner.store import area_names, kv_get

FIXED_FIRST = ("Class", "Exam", "Meeting", "Appointment", "Event")  # events before the prep that comes `before:` them


def source_row(ctx: Ctx, source_id: int) -> dict[str, Any]:
    found = one(ctx.conn, "SELECT * FROM sources WHERE user_id = ? AND id = ?", [ctx.user_id, source_id])
    if found is None:
        raise FieldError("id", f"no source {source_id}")
    return found


def feed_address(link: str) -> str:
    """A calendar link as it's fetched: webcal:// (Canvas's and Outlook's own form) is the same address over https. One
    copied without its beginning can't be read, and isn't known for the key it is where links are left out (the log,
    Diagnose), so it's refused, in words without it (24 Dec, the audit)."""
    address = re.sub(r"^webcals?://", "https://", link.strip(), flags=re.IGNORECASE)
    if not re.match(r"https?://[^/\s]", address, re.IGNORECASE):
        raise FieldError("url", "a calendar link starts with https:// or webcal://: copy the whole link")
    return address


@command("source_add")
def source_add(ctx: Ctx, inp: SourceInput) -> Changed:
    """Add a calendar feed to read into the inbox; one from a service's box is read as that service's (C96)."""
    config: dict[str, Any] = {"url": feed_address(inp.url)}
    trusted = inp.trusted
    if inp.service is not None:
        service = LINKS.get(inp.service)
        if service is None:
            raise FieldError("service", f"Friday doesn't know “{inp.service}”")
        config |= {"service": inp.service, "kind": service.kind}
        trusted = trusted or service.trusted
    added = {"kind": inp.kind, "name": inp.name, "config": json.dumps(config), "trusted": int(trusted)}
    same = one(ctx.conn, "SELECT id, enabled FROM sources WHERE user_id = ? AND kind = ? AND name = ?",
               [ctx.user_id, inp.kind, inp.name])  # fmt: skip
    if same and same["enabled"]:
        raise FieldError("name", f"You already read a link called {inp.name}: remove it first, or give this one a name")
    if same:  # one you removed (10 Nov: adding it again was refused, the name taken): read again, at its new address
        again = {"enabled": 1, "last_error": None, "failures": 0, "last_sync_utc": None}
        ctx.db.update("sources", {"id": same["id"]}, added | again)
    else:
        ctx.db.insert("sources", added)
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "sync_now"}, {"value": json.dumps(ctx.now_text)})
    return Changed(message=f"Added {inp.name}; it syncs within a minute")


@command("source_edit")
def source_edit(ctx: Ctx, inp: SourceEditInput) -> Changed:
    """Rename a source, change its URL, trust it, or switch it off."""
    found = source_row(ctx, inp.id)
    changes: dict[str, Any] = {}
    if inp.name is not None:
        taken = one(ctx.conn, "SELECT 1 AS yes FROM sources WHERE user_id = ? AND kind = ? AND name = ? AND id != ?",
                    [ctx.user_id, found["kind"], inp.name, inp.id])  # fmt: skip
        if taken:  # was a database error (audit, 12 Nov)
            raise FieldError("name", f"You already read one called {inp.name}: give this one another name")
        changes["name"] = inp.name
    config = json.loads(found["config"])
    if inp.url is not None and feed_address(inp.url) != config.get("url"):
        # read within the minute, as one you add is (23 Dec, the audit: the row kept the old link's error, and the new
        # one wasn't tried for up to half an hour)
        changes["config"] = json.dumps(config | {"url": feed_address(inp.url)})
        changes |= {"last_error": None, "failures": 0, "last_sync_utc": None}
        ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "sync_now"}, {"value": json.dumps(ctx.now_text)})
    if inp.trusted is not None:
        changes["trusted"] = int(inp.trusted)
    if inp.enabled is not None:
        changes["enabled"] = int(inp.enabled)
    ctx.db.update("sources", {"id": inp.id}, changes)
    return Changed(message=f"Saved {changes.get('name', found['name'])}")


@command("source_remove")
def source_remove(ctx: Ctx, inp: SourceRemoveInput) -> Changed:
    """Stop reading a source; with `forget`, also delete what it brought in that you haven't accepted."""
    found = source_row(ctx, inp.id)
    if inp.forget:
        kept = 0
        for r in rows(ctx.conn, "SELECT id FROM raw_inputs WHERE source_id = ?", [inp.id]):
            for s in rows(ctx.conn, "SELECT id, status FROM suggestions WHERE raw_input_id = ?", [r["id"]]):
                if s["status"] == "accepted":
                    # yours now (audit, 12 Nov: forgetting deleted these too): let go of the input, whose delete
                    # would otherwise take it along
                    ctx.db.update("suggestions", {"id": s["id"]}, {"raw_input_id": None})
                    kept += 1
                else:
                    ctx.db.delete("suggestions", {"id": s["id"]})
            ctx.db.delete("raw_inputs", {"id": r["id"]})
        ctx.db.delete("sources", {"id": inp.id})
        # what came straight in you accepted nothing of (24 Dec, the audit: a job's shifts, by its own link)
        yours = "already in your plan" if found["trusted"] else "you accepted"
        what = f"; the {kept} {yours} stay" if kept > 1 else f"; the one {yours} stays" if kept else ""
        return Changed(message=f"Removed {found['name']} and what it brought in{what}")
    ctx.db.update("sources", {"id": inp.id}, {"enabled": 0})
    return Changed(message=f"Stopped reading {found['name']}")


@command("sync_now")
def sync_now(ctx: Ctx, inp: Empty) -> Changed:
    """Read every source within the minute instead of at the next poll."""
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "sync_now"}, {"value": json.dumps(ctx.now_text)})
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "integrations_now"}, {"value": json.dumps(True)})  # C96
    from friday.integrations.sync import READ_NOW  # the sync runs commands: imported here, not at the top

    READ_NOW.set()  # the integrations read at once
    return Changed(message="Syncing within a minute")


@command("document_add")
def document_add(ctx: Ctx, inp: DocumentInput) -> Changed:
    """A document to read for tasks (a syllabus, a handout): it is read within a minute, into the inbox."""
    if len(inp.content) > 14_000_000:
        raise FieldError("content", "too big; the limit is about 10 MB")
    content, media_type = inp.content, inp.media_type
    if looks_like_html(inp.name, media_type, content):  # a saved web page: read as the text a reader sees
        content, media_type = html_text(content), "text/plain"
        if not content:
            raise FieldError("content", f"{inp.name} has no text in it")
    source = one(ctx.conn, "SELECT id FROM sources WHERE user_id = ? AND kind = 'upload'", [ctx.user_id])
    source_id = source["id"] if source else ctx.db.insert("sources", {"kind": "upload", "name": "Uploads"})
    digest = hashlib.sha256(inp.content.encode()).hexdigest()
    # The same file again (29 Oct: a syllabus uploaded twice was a server error): what became of it, or, if it
    # couldn't be read, read again.
    before = one(ctx.conn, "SELECT * FROM raw_inputs WHERE source_id = ? AND external_id = ?", [source_id, digest[:24]])
    if before is not None:
        if before["status"] == "failed":
            ctx.db.update("raw_inputs", {"id": before["id"]}, {"status": "new", "error": None})
            return Changed(message=reading(ctx, inp.name, " again"))
        return Changed(message=f"You uploaded {inp.name} already: {became(ctx, before)}")
    ctx.db.insert(
        "raw_inputs",
        {
            "source_id": source_id,
            "external_id": digest[:24],
            "received_utc": ctx.now_text,
            "content_hash": digest,
            "title": inp.name,
            "media_type": media_type,
            "content": content,
        },
    )
    return Changed(message=reading(ctx, inp.name))


def reading(ctx: Ctx, name: str, again: str = "", what_comes: str = "its suggestions come") -> str:
    """What happens to a document now: read within the minute, or what it waits for."""
    AiCommand(ctx.conn, ctx.user_id).ask_now()
    why = waits_for(ctx)
    if why:
        return f"{name} waits to be read. {why}"
    return f"Reading {name}{again}; {what_comes} into the inbox within a minute"


def waits_for(ctx: Ctx) -> str | None:
    """Why a document can't be read now, in words to act on: no AI to read it, the day's reads used up, or the AI
    refusing (23 Dec, the audit: with no AI it was "being read…" for ever)."""
    why = llm.describe(ctx.settings["llm"])["why"] or spent(ctx)
    if why:
        return f"{why}."
    said = one(ctx.conn, "SELECT last_error FROM sources WHERE user_id = ? AND kind = 'upload'", [ctx.user_id])
    return said["last_error"] if said else None


def forget_refusals(conn: sqlite3.Connection, user_id: int) -> None:
    """Another key or another AI: what the last one said of a reading isn't why anything waits now (24 Dec, the audit:
    the new key was said to be refused too, until the next reading). A source that can't be read keeps its own."""
    conn.execute(
        "UPDATE sources SET last_error = NULL WHERE user_id = ? AND failures = 0 "
        "AND kind IN ('upload', 'gmail', 'mail', 'slack')",
        [user_id],
    )


def became(ctx: Ctx, raw: dict) -> str:
    """What an uploaded document came to, in a few words: still being read, or what it found and where that went."""
    if raw["status"] == "new":
        why = waits_for(ctx)
        return f"it waits to be read. {why}" if why else "it's still being read"
    twins = dict(kv_get(ctx.conn, "set_aside_twins", {}, ctx.user_id) or {})
    found = rows(ctx.conn, "SELECT id, status, duplicate_of FROM suggestions WHERE raw_input_id = ?", [raw["id"]])
    if not found:
        return "it was read, and had nothing to plan in it"

    def count(test: Any) -> int:
        return sum(1 for s in found if test(s))

    parts = [
        (count(lambda s: s["status"] == "pending"), "waiting in your Inbox"),
        (count(lambda s: s["status"] == "accepted"), "added"),
        (count(lambda s: s["status"] == "superseded" and s["duplicate_of"] is not None), "you have already"),
        (count(lambda s: s["status"] == "superseded" and str(s["id"]) in twins), "in your Inbox from elsewhere"),
        (count(lambda s: s["status"] == "rejected"), "turned down"),
    ]
    return f"it found {len(found)}: " + ", ".join(f"{n} {say}" for n, say in parts if n)


@query("documents")
def documents(ctx: Ctx, inp: Empty) -> list[DocumentOut]:
    """Every syllabus or handout you uploaded, newest first: read or not (and why), and what it found."""
    twins = dict(kv_get(ctx.conn, "set_aside_twins", {}, ctx.user_id) or {})  # set aside for the same one waiting
    waits = waits_for(ctx)
    out = []
    for r in rows(
        ctx.conn,
        "SELECT r.*, (SELECT count(*) FROM suggestions s WHERE s.raw_input_id = r.id) AS found, "
        "(SELECT count(*) FROM suggestions s WHERE s.raw_input_id = r.id AND s.status = 'pending') AS waiting, "
        "(SELECT count(*) FROM suggestions s WHERE s.raw_input_id = r.id AND s.status = 'accepted') AS accepted, "
        "(SELECT count(*) FROM suggestions s WHERE s.raw_input_id = r.id AND s.status = 'superseded' "
        "AND s.duplicate_of IS NOT NULL) AS aside, "
        "(SELECT group_concat(s.id) FROM suggestions s WHERE s.raw_input_id = r.id AND s.status = 'superseded' "
        "AND s.duplicate_of IS NULL) AS twins "
        "FROM raw_inputs r JOIN sources src ON src.id = r.source_id WHERE r.user_id = ? AND src.kind = 'upload' "
        "ORDER BY r.received_utc DESC, r.id DESC",
        [ctx.user_id],
    ):
        media = r["media_type"] or ""
        status = {"new": "reading", "failed": "failed", "ignored": "skipped"}.get(r["status"], "read")
        out.append(
            DocumentOut(
                id=r["id"],
                name=r["title"] or "Untitled",
                kind="pdf" if media == "application/pdf" else "image" if media.startswith("image/") else "text",
                received=ctx.local(r["received_utc"]) or "",
                status=status,
                error=r["error"] if status == "failed" else waits if status == "reading" else None,
                found=r["found"],
                waiting=r["waiting"],
                accepted=r["accepted"],
                aside=r["aside"],
                elsewhere=sum(1 for i in (r["twins"] or "").split(",") if i and i in twins),
            )
        )
    return out


@command("document_retry")
def document_retry(ctx: Ctx, inp: ItemRef) -> Changed:
    """Read a document again that couldn't be read (now that it can be: a PDF's text is read out for the claude
    command); it's read within a minute, into the inbox."""
    found = one(
        ctx.conn,
        "SELECT r.* FROM raw_inputs r JOIN sources s ON s.id = r.source_id WHERE r.id = ? AND r.user_id = ? "
        "AND s.kind = 'upload'",
        [inp.id, ctx.user_id],
    )
    if found is None:
        raise FieldError("id", f"no uploaded document {inp.id}")
    if found["status"] != "failed":
        raise FieldError("id", f"{found['title']} isn't one that failed")
    ctx.db.update("raw_inputs", {"id": inp.id}, {"status": "new", "error": None})
    return Changed(message=reading(ctx, found["title"], " again", "what it finds comes"))


@command("suggestion_accept", affects_plan=True)
def suggestion_accept(ctx: Ctx, inp: SuggestionInput) -> Changed:
    """Accept a suggestion (with your edits): its item is added, or the item it duplicates or changes is edited,
    or, for an event that was cancelled, dropped."""
    found = one(ctx.conn, "SELECT * FROM suggestions WHERE user_id = ? AND id = ?", [ctx.user_id, inp.id])
    if found is None or found["status"] != "pending":
        raise FieldError("id", f"no pending suggestion {inp.id}")
    said = as_shown(ctx, found)
    item_id = apply(ctx, found | {"input": json.dumps(said)}, said | inp.edits, inp.edits)
    ctx.db.update(
        "suggestions", {"id": inp.id}, {"status": "accepted", "decided_utc": ctx.now_text, "item_id": item_id}
    )
    # What it made may be what another suggestion proposes too (the same assignment from mail and from Canvas).
    gone = set_aside_waiting(
        ctx.conn, ctx.settings, ctx.user_id, ctx.now_utc, lambda i, f: ctx.db.update("suggestions", {"id": i}, f)
    )
    return Changed(message=f"Accepted; set aside {gone} you now have" if gone else "Accepted")


def as_shown(ctx: Ctx, suggestion: dict[str, Any]) -> dict[str, Any]:
    """What a suggestion says as its card shows it: a repeat's next time moves on while it waits, and an end changed
    there is that time's (24 Dec, the audit: held against the time it was read with, a chess club's evening lasted a
    week)."""
    said = json.loads(suggestion["input"])
    return coming(said, ctx.tz, ctx.now_utc) or said


@command("suggestion_restore")
def suggestion_restore(ctx: Ctx, inp: SuggestionInput) -> Changed:
    """Ask about a suggestion set aside as a duplicate after all ("Add anyway"): back in the inbox, never set aside
    again."""
    found = one(ctx.conn, "SELECT status FROM suggestions WHERE user_id = ? AND id = ?", [ctx.user_id, inp.id])
    if found is None or found["status"] != "superseded":
        raise FieldError("id", f"no suggestion {inp.id} set aside")
    ctx.db.update("suggestions", {"id": inp.id}, {"status": "pending", "duplicate_of": None})
    kept = [*(kv_get(ctx.conn, RESTORED, [], ctx.user_id) or []), inp.id]
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": RESTORED}, {"value": json.dumps(kept)})
    return Changed(message="Back in your inbox")


EVENT_MIN = 60  # an event read with a start and no end lasts this long until you say otherwise


def with_end(fields: dict[str, Any], presets: dict[str, Any]) -> dict[str, Any]:
    """An event read with a start and no end ("the social starts at 10pm") ends an hour later: without an end it
    couldn't be added, and accepting it failed (27 Oct, "Salsa Halloween Social"). You can change the end before."""
    preset = presets.get(fields.get("preset"))
    if preset is None or preset.when != "fixed" or not fields.get("start") or fields.get("end"):
        return fields
    try:
        start = datetime.fromisoformat(str(fields["start"]))
    except ValueError:
        return fields
    return fields | {"end": (start + timedelta(minutes=EVENT_MIN)).isoformat(timespec="minutes")}


def said_there(ctx: Ctx, raw_id: int | None) -> dict[str, float] | None:
    """The size the instructions of what was brought say (commands/sizes.py)."""
    found = one(ctx.conn, "SELECT counted FROM raw_inputs WHERE id = ?", [raw_id]) if raw_id else None
    return kept(found["counted"]).size if found else None


def apply(
    ctx: Ctx, suggestion: dict[str, Any], fields: dict[str, Any], yours: dict[str, Any] | None = None
) -> int | None:
    """Run the suggested command with its fields, `yours` those you set on the card; returns the item it made or
    changed."""
    before = fields.pop("before_title", None)
    # A feed's repeat changed or gone is the whole repeat, not its first time (audit, 8 Nov); Google's and the Mac's
    # say each time on its own, so a moved time there is that time.
    calendar = source_kind(ctx, suggestion)
    whole = calendar == "ics"
    if suggestion["command"] == "drop":
        item = require_item(ctx, fields["id"])
        if whole and item.series_id is not None and not load_series(ctx, item.series_id)["external_id"]:
            series_stop(ctx, SeriesRef(id=item.series_id))
            return item.id if one(ctx.conn, "SELECT 1 FROM items WHERE id = ?", [item.id]) else None
        if item.status != "todo":  # done or deleted while the card was open: as you left it
            return item.id
        return drop(ctx, ItemRef(id=fields["id"])).item.id
    back = came_back(ctx, suggestion, fields) if calendar in CALENDARS and suggestion["command"] == "add" else None
    if back is not None:  # on a calendar again: the same event, as that calendar has it now
        suggestion, fields = suggestion | {"command": "edit"}, fields | {"id": back}
    began = as_it_began(fields, json.loads(suggestion["input"]), ctx.tz)  # a repeat's, from its first (feeds.py)
    if suggestion["command"] == "edit" or suggestion["duplicate_of"]:
        target = fields.pop("id", None) or suggestion["duplicate_of"]
        # What a reading says again; an event's place too (27 Oct), when it's an event that changed.
        kept = ("title", "due", "start", "end", "duration_min", "release") + (
            ("location",) if suggestion["command"] == "edit" else ()
        )
        keep = {k: v for k, v in fields.items() if k in kept}
        if calendar in CALENDARS and suggestion["command"] == "edit":
            # timed or all day, free or busy, when the calendar changed that (audit, 8 Nov: made all day there, it
            # stayed 9–5 here; made busy there, it stayed free)
            keep |= marks_changed(ctx.conn, suggestion["raw_input_id"], target, fields, suggestion["id"])
        # what you set on the card, whatever it is (23 Dec, the audit: a kind, tag or place set there was thrown away)
        keep |= {k: v for k, v in (yours or {}).items() if k in ItemFields.model_fields and k != "every"}
        item = require_item(ctx, target)
        typed = keep.get("title") != json.loads(suggestion["input"]).get("title")  # a name you typed is yours
        if "title" in keep and not typed and not source_named_it(ctx, suggestion, item.title, target):
            del keep["title"]  # your name for it stays (9 Nov: "Chem 2090 Problem Set 11" became the mail's "PS11")
        if suggestion["command"] == "edit" and is_todo_app(calendar):
            # a to-do app owns these too (its docstring); your own notes on it stay yours, as a name you gave it does
            keep |= {k: v for k, v in fields.items() if k == "firmness"}
            had = source_said(ctx.conn, suggestion["raw_input_id"]).get("notes")
            if "notes" in fields and (item.notes or "").strip() == (had or "").strip():
                keep["notes"] = fields["notes"]
        if whole and suggestion["command"] == "edit" and began.get("every"):  # when it repeats has changed
            return repeat_as_said(ctx, item, keep, began)
        if whole and item.series_id is not None and item.occurrence_date and suggestion["command"] == "edit":
            keep["from_date"] = item.occurrence_date
        changed = edit(ctx, EditInput(id=target, **keep)).item.id
        if back is not None or (suggestion["batch"] or "").startswith("repeat:"):  # one time of another repeat now
            copies.join_repeat(ctx, changed, suggestion["batch"])
        return changed
    if before:
        exam = find_item(ctx, before)
        fields["before"] = [exam] if exam else []
    no_tag = fields.get("area") == ""
    if fields.get("area") is None:  # "CS 2110 A5" goes under the CS 2110 tag, once there is one; "" is No tag, picked
        tags = list(area_names(ctx.conn, ctx.user_id).values())
        found = course_tag(str(fields.get("title", "")), tags)
        fields["area"] = found if found in tags else None
    repeating = (suggestion["batch"] or "").startswith("repeat:")
    if repeating:
        fields |= imported_fields(ctx, suggestion["batch"], fields)
    fields = with_end(fields, ctx.settings["presets"])  # one suggested before events read without an end got one
    if calendar in CALENDARS:  # a feed's or a calendar's own: it stays theirs, never copied to another
        fields["calendar"] = ""  # (audit, 8 Nov: a Canvas repeat's times were copied into Google every night)
    fields |= {k: began[k] for k in ("start", "end", "due", "every") if "first" in fields and began.get(k)}
    given = AddInput(**{k: v for k, v in fields.items() if k in AddInput.model_fields})
    made = add(ctx, given, zone=fields.get("zone"), instructions=said_there(ctx, suggestion["raw_input_id"]))
    if made.item and repeating:
        attach_to_series(ctx, made.item.id, suggestion["batch"], no_tag=no_tag)
    if made.item is None and made.series_id is not None:  # a repeat: tied to its first time, so a later reading finds
        first = one(  # what it made (audit: a moved or removed repeat in the feed was made again beside it)
            ctx.conn, "SELECT id FROM items WHERE series_id = ? ORDER BY start_utc, id LIMIT 1", [made.series_id]
        )
        return first["id"] if first else None
    return made.item.id if made.item else None


def repeat_as_said(ctx: Ctx, item: Item, keep: dict[str, Any], began: dict[str, Any]) -> int | None:
    """A calendar link's repeat changed there: in Friday too, whole, its new name and place on every time to come. An
    event it now repeats becomes a repeat."""
    rest = {k: v for k, v in keep.items() if k not in ("start", "end", "due", "release")}
    if rest and item.series_id is not None and item.occurrence_date:
        rest["from_date"] = item.occurrence_date
    if rest:
        edit(ctx, EditInput(id=item.id or 0, **rest))
    series_id = item.series_id or repeat(ctx, RepeatInput(id=item.id or 0, every=began["every"])).id
    return follow(ctx, series_id, began) or item.id


def came_back(ctx: Ctx, suggestion: dict[str, Any], fields: dict[str, Any]) -> int | None:
    """The event a calendar has again after it left with one (commands/copies.py), open again and read from there."""
    raw_id = suggestion["raw_input_id"]
    item_id = returning(ctx.conn, ctx.settings, ctx.user_id, ctx.now_utc, raw_id, fields)
    if item_id is None:
        return None
    copies.come_back(ctx, item_id, raw_id)
    alert = fields.get("alert_min")
    if "alert_min" in fields and (last_read(ctx.conn, item_id) or {}).get("alert_min", -1) != alert:
        ctx.db.update("items", {"id": item_id}, {"alert_min": alert})  # changed there meanwhile
    return item_id


CALENDARS = ("ics", "gcal", "mac")


def is_todo_app(kind: str | None) -> bool:
    from friday.integrations.sync import is_integration  # the sync runs commands: imported here, not at the top

    return kind is not None and is_integration(kind)


def source_said(conn: sqlite3.Connection, raw_id: int) -> dict[str, Any]:
    """What a source said of a to-do as you have it: each field as it last came in (one set aside as the same as yours
    said it too)."""
    said: dict[str, Any] = {}
    for s in rows(
        conn,
        "SELECT input FROM suggestions WHERE raw_input_id = ? AND (status = 'accepted' "
        "OR (status = 'superseded' AND duplicate_of IS NOT NULL)) ORDER BY id",
        [raw_id],
    ):
        said |= json.loads(s["input"])
    return said


def source_named_it(ctx: Ctx, suggestion: dict[str, Any], title: str, item_id: int | None = None) -> bool:
    """The item still has the name its source gave it, so a new reading may rename it: an event a calendar renamed is
    renamed here. One you named, or renamed since, keeps your name: a match to something you already have (an email's
    "PS11" for your "Chem 2090 Problem Set 11") never renames it."""
    if suggestion["duplicate_of"] and suggestion["command"] != "edit":
        return False
    earlier = one(
        ctx.conn,
        "SELECT input FROM suggestions WHERE raw_input_id = ? AND id != ? AND status = 'accepted' "
        "AND (? IS NULL OR item_id = ?) ORDER BY id DESC",  # an exam's own, not its prep's
        [suggestion["raw_input_id"], suggestion["id"], item_id, item_id],
    )
    return earlier is not None and json.loads(earlier["input"]).get("title") == title


def source_kind(ctx: Ctx, suggestion: dict[str, Any]) -> str | None:
    found = one(
        ctx.conn,
        "SELECT src.kind FROM raw_inputs r JOIN sources src ON src.id = r.source_id WHERE r.id = ?",
        [suggestion["raw_input_id"]],
    )
    return found["kind"] if found else None


@command("suggestion_reject")
def suggestion_reject(ctx: Ctx, inp: SuggestionInput) -> Changed:
    """Turn a suggestion down."""
    found = one(ctx.conn, "SELECT status FROM suggestions WHERE user_id = ? AND id = ?", [ctx.user_id, inp.id])
    if found is None or found["status"] != "pending":
        raise FieldError("id", f"no pending suggestion {inp.id}")
    ctx.db.update("suggestions", {"id": inp.id}, {"status": "rejected", "decided_utc": ctx.now_text})
    # its copies waiting from other sources go with it: you said no to the thing, not to one letter about it (23 Nov)
    gone = set_aside_waiting(
        ctx.conn, ctx.settings, ctx.user_id, ctx.now_utc, lambda i, f: ctx.db.update("suggestions", {"id": i}, f)
    )
    return Changed(message=f"Rejected, with {gone} more of the same" if gone else "Rejected")


@command("batch_accept", affects_plan=True)
def batch_accept(ctx: Ctx, inp: BatchInput) -> BatchOut:
    """Accept every pending suggestion of a batch (a syllabus, or a repeating event's instances): events first, so
    prep can come before them. One that can't be added stays waiting, and is named; so does one whose date the words it
    was read from don't say (24 Dec: the card said so, and all of them were taken unread), unless you give the date."""
    found = pending_batch(ctx, inp.batch)
    found.sort(key=lambda s: (json.loads(s["input"]) | inp.edits).get("preset") not in FIXED_FIRST)
    refused: dict[int, str] = {}
    for s in found:
        said = as_shown(ctx, s)
        fields = said | inp.edits
        name = str(fields.get("title") or "One")
        if (doubt := json.loads(s["quotes"] or "{}").get("doubt")) and not set(extract.DATE_FIELDS) & set(inp.edits):
            refused[s["id"]] = f"{name} waits for you: {doubt}"
            continue
        try:
            with ctx.db.together():
                item_id = apply(ctx, s | {"input": json.dumps(said)}, fields, inp.edits)
        except ValueError as error:  # one the AI wrote wrong waits, the rest go in (23 Dec, the audit: it refused all)
            refused[s["id"]] = f"{name} couldn't be added: {why_not(error)}"
            continue
        ctx.db.update(
            "suggestions", {"id": s["id"]}, {"status": "accepted", "decided_utc": ctx.now_text, "item_id": item_id}
        )
    if len(refused) == len(found):
        raise FieldError("batch", "; ".join(refused.values()))
    words = "; ".join([f"Accepted {len(found) - len(refused)}", *refused.values()])
    return BatchOut(message=words, waiting=sorted(refused))


def why_not(error: ValueError) -> str:
    """Why a suggestion couldn't be added, as a sentence goes on: "its end must be after the start"."""
    if not isinstance(error, FieldError):
        return "Friday can't read its times"
    said = str(error).partition(": ")[2]
    part = {"start_utc": "its start", "end_utc": "its end", "due_utc": "its due time"}.get(error.field)
    return f"{part} {said}" if part and said.startswith("must ") else said


def pending_batch(ctx: Ctx, batch: str) -> list[dict[str, Any]]:
    found = rows(
        ctx.conn,
        "SELECT * FROM suggestions WHERE user_id = ? AND batch = ? AND status = 'pending' ORDER BY id",
        [ctx.user_id, batch],
    )
    if not found:
        raise FieldError("batch", "nothing pending in that batch")
    return found


@command("ask_ai", logged=False)
def ask_ai(ctx: Ctx, inp: AskInput) -> dict[str, Any]:
    """Read a quick-add line the grammar can't, with the LLM (§22.7): the fields it would add, for you to confirm."""
    client = llm.client(ctx.settings["llm"])
    if client is None:
        raise FieldError("text", llm.missing(ctx.settings["llm"]))
    spend_check(ctx)
    fields, used = extract.quick_add(
        client,
        ctx.settings["llm"].model,
        inp.text,
        ctx.today,
        ctx.tz,
        list(area_names(ctx.conn, ctx.user_id).values()),
        list(ctx.settings["presets"]),
        ctx.settings["notes"],
    )
    record_spend(ctx.conn, ctx.user_id, ctx.today.isoformat(), used)
    return fields


def spend(conn: Any, user_id: int, day: str) -> dict[str, int]:
    return (kv_get(conn, "llm_usage", {}, user_id) or {}).get(day, {"calls": 0, "tokens": 0})


def spend_check(ctx: Ctx) -> None:
    why = spent(ctx)
    if why:
        raise FieldError("text", why)


def spent(ctx: Ctx) -> str | None:
    """Today's limit on the AI reached, in words: when it starts again, and what to do meanwhile. Settings changes how
    many reads a day has, not how long they are."""
    used, budget = spend(ctx.conn, ctx.user_id, ctx.today.isoformat()), ctx.settings["llm"]
    if used["calls"] >= budget.daily_calls:
        return ("Friday has used today's AI reads. They start again tomorrow, or raise the daily limit in "
                "Settings → Integrations → AI")  # fmt: skip
    if used["tokens"] >= budget.daily_tokens:
        return "Friday has used today's AI tokens: what it read was long. They start again tomorrow"
    return None


def record_spend(conn: Any, user_id: int, day: str, tokens: int) -> None:
    with joined(conn):  # one at a time: two calls ending at once counted as one (23 Dec, the audit)
        usage = kv_get(conn, "llm_usage", {}, user_id) or {}
        today = usage.get(day, {"calls": 0, "tokens": 0})
        usage = {day: {"calls": today["calls"] + 1, "tokens": today["tokens"] + tokens}}  # only today is kept
        conn.execute(
            "INSERT INTO kv (user_id, key, value) VALUES (?, 'llm_usage', ?) ON CONFLICT (user_id, key) "
            "DO UPDATE SET value = excluded.value",
            [user_id, json.dumps(usage)],
        )


CALENDARS = ("ics", "gcal", "mac")


def source_text(s: dict[str, Any], tz: str | None = None) -> str | None:
    """What a suggestion was read from, as you'd read it: a calendar event in words (25 Nov, the user: "the evidence is
    just a raw json": an event from the Mac's calendars showed its data as stored), else the text itself."""
    if s["content"] is None:
        return None
    if s["kind"] in CALENDARS:
        return event_words(s["content"], tz)  # an .ics event's raw lines: none, as before; the quotes say enough
    if not str(s["media_type"]).startswith("text/"):
        return None
    return s["content"][:20_000]


def event_words(content: str, tz: str | None) -> str | None:
    """A calendar event as stored (Google's shape: summary, start and end, location, description) in words: its title
    as written (so what Friday quoted from it is highlighted), its day and time on your clock, and where."""
    try:
        event = json.loads(content)
    except ValueError:
        return None
    if not isinstance(event, dict):
        return None
    lines = [str(event.get("summary") or event.get("title") or "").strip()]
    start, end = event.get("start") or {}, event.get("end") or {}
    if start.get("dateTime"):
        a, b = (
            datetime.fromisoformat(start["dateTime"]),
            datetime.fromisoformat(end.get("dateTime") or start["dateTime"]),
        )
        if tz:
            a, b = a.astimezone(ZoneInfo(tz)), b.astimezone(ZoneInfo(tz))
        lines.append(f"{moment_words(a)}–{clock_time(b)}" if a.date() == b.date() else
                     f"{moment_words(a)} – {moment_words(b)}")  # fmt: skip
    elif start.get("date"):
        a = datetime.fromisoformat(start["date"])
        last = (
            datetime.fromisoformat(end["date"]) - timedelta(days=1) if end.get("date") else a
        )  # Google's end: the day after
        lines.append(f"{day_words(a)}, all day" if last <= a else f"{day_words(a)} – {day_words(last)}")
    if event.get("location"):
        lines.append(str(event["location"]))
    if event.get("description"):
        lines.append(str(event["description"])[:2_000])
    text = "\n".join(line for line in lines if line)
    return text or None


def repeat_words(every: str | None) -> str | None:
    if not every:
        return None
    return describe(every.removeprefix("rrule:")) if every.startswith("rrule:") else f"every {every}"


SET_ASIDE_DAYS = 14


def set_aside_of(ctx: Ctx) -> list[SetAsideOut]:
    """The last two weeks' suggestions set aside as what you have, newest first, each with why."""
    twins = kv_get(ctx.conn, "set_aside_twins", {}, ctx.user_id) or {}
    since = format_utc(ctx.now_utc - SET_ASIDE_DAYS * 1440)
    found = rows(
        ctx.conn,
        "SELECT s.id, s.input, s.created_utc, s.duplicate_of, i.title AS of_title, i.status AS of_status "
        "FROM suggestions s LEFT JOIN items i ON i.id = s.duplicate_of WHERE s.user_id = ? AND s.status = 'superseded' "
        "AND s.created_utc >= ? AND s.command IN ('add', 'edit') ORDER BY s.id DESC LIMIT 60",
        [ctx.user_id, since],
    )
    out = []
    away, left = ctx.hidden.suggestions, copies.leavers(ctx.conn, ctx.user_id)
    for r in found:
        if r["duplicate_of"] is None and str(r["id"]) not in twins:
            continue  # set aside by a newer reading of the same mail or feed, not as a duplicate
        if r["id"] in away:
            continue  # a hidden calendar's, or what it has too (planner/hidden.py)
        why = (
            "Also waiting in your inbox"
            if r["duplicate_of"] is None
            else f"You have {r['of_title']}"
            if r["of_status"] == "todo"
            else f"Done: {r['of_title']}"
            if r["of_status"] == "done"
            else f"You skipped {r['of_title']}"
            if r["of_status"] == "skipped"
            else f"It left your calendar: {r['of_title']}"
            if r["duplicate_of"] in left
            else f"You deleted {r['of_title']}"
        )
        title = json.loads(r["input"] or "{}").get("title") or ""
        out.append(SetAsideOut(id=r["id"], title=title, why=why, created=ctx.local(r["created_utc"]) or ""))
    return out


@query("inbox")
def inbox(ctx: Ctx, inp: Empty) -> InboxOut:
    """Pending suggestions, the newest reads first and each read's in date order, with where each came from; the
    sources and today's AI spend."""
    found = rows(
        ctx.conn,
        # only what's shown: a scan of 10 MB was read once a date it holds, a second at every look (24 Dec, the audit)
        "SELECT s.*, r.title AS origin, CASE WHEN r.media_type LIKE 'text/%' OR src.kind IN ('ics', 'gcal', 'mac') "
        "THEN r.content END AS content, r.media_type, r.counted, src.name AS source, src.kind FROM suggestions s "
        "LEFT JOIN raw_inputs r ON r.id = s.raw_input_id LEFT JOIN sources src ON src.id = r.source_id "
        "WHERE s.user_id = ? AND s.status = 'pending' AND (s.batch IS NULL OR s.batch NOT LIKE 'repeat:%') "
        "ORDER BY substr(s.created_utc, 1, 16) DESC, "
        "coalesce(json_extract(s.input, '$.due'), json_extract(s.input, '$.start'), '9999'), s.id",
        [ctx.user_id],
    )
    away = ctx.hidden.suggestions  # a hidden calendar's, or an invitation it has too: out of sight (planner/hidden.py)
    found = [s for s in found if s["id"] not in away]
    repeats = rows(  # waiting to be imported in Settings → Repeating, not here
        ctx.conn,
        "SELECT id, batch FROM suggestions WHERE user_id = ? AND status = 'pending' AND batch LIKE 'repeat:%'",
        [ctx.user_id],
    )
    set_aside = set_aside_of(ctx)
    suggestions = [
        SuggestionOut(
            id=s["id"],
            source=s["source"] or "",
            origin=s["origin"] or "",
            command=s["command"],
            input={k: v for k, v in as_shown(ctx, s).items() if k != "times"},  # (Friday's own note: lastread.py)
            quotes=json.loads(s["quotes"]),
            confidence=s["confidence"],
            duplicate_of=s["duplicate_of"],
            batch=s["batch"],
            created=ctx.local(s["created_utc"]) or "",
            repeat=repeat_words(json.loads(s["input"]).get("every")),
            source_kind=s["kind"] or "",
            source_text=source_text(s, ctx.tz),
            guess_min=guessed_minutes(ctx, json.loads(s["input"]), kept(s["counted"]).size)
            if s["command"] == "add"
            else None,
        )
        for s in found
    ]
    sources = [
        SourceOut(
            id=r["id"],
            kind=r["kind"],
            name=r["name"],
            trusted=bool(r["trusted"]),
            enabled=bool(r["enabled"]),
            last_sync=ctx.local(r["last_sync_utc"]),
            last_error=r["last_error"],
            service=json.loads(r["config"] or "{}").get("service"),
            account=json.loads(r["config"] or "{}").get("account"),
        )
        for r in rows(ctx.conn, "SELECT * FROM sources WHERE user_id = ? ORDER BY id", [ctx.user_id])
    ]
    budget = ctx.settings["llm"]
    used = spend(ctx.conn, ctx.user_id, ctx.today.isoformat())
    llm_state = {
        **llm.describe(budget),  # which AI, whether it can be asked ("ready"), whether a key is saved ("key")
        "calls": used["calls"],
        "daily_calls": budget.daily_calls,
        "tokens": used["tokens"],
        "daily_tokens": budget.daily_tokens,
        "model": budget.model,
    }
    from friday.commands.pointless import archived  # noqa: PLC0415 (pointless runs commands through the registry)

    return InboxOut(
        archived=archived(ctx.conn, ctx.now_utc, ctx.user_id),
        set_aside=set_aside,
        suggestions=suggestions,
        sources=sources,
        llm=llm_state,
        repeats=len({r["batch"] for r in repeats if r["id"] not in away}),
    )
