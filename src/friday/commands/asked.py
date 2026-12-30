"""What waits in the Inbox, wherever it was read (25 Dec, change 1). The device that reads your mail, calendars and
classes has each suggestion with all it was read from; your other devices have it as a card (`cards`), which says as
much as answering it takes (commands/cards.py). Every command that shows or answers one reads both here."""

import json
import sqlite3
from collections.abc import Callable
from typing import Any

from friday.commands import copies
from friday.commands.changed_there import marks_of, said_before
from friday.commands.duplicates import returning
from friday.commands.lastread import last_read
from friday.commands.mail import MAIL_KINDS
from friday.commands.registry import Ctx
from friday.commands.sizes import kept
from friday.core.db import one, rows

CALENDARS = ("ics", "gcal", "mac")
Fields = dict[str, Any]


class Origin:
    """What a suggestion's source says beyond its card, for accepting it."""

    def __init__(self, ctx: Ctx, suggestion: dict[str, Any]) -> None:
        self.ctx, self.suggestion, self.raw_id = ctx, suggestion, suggestion["raw_input_id"]
        found = one(
            ctx.conn,
            "SELECT src.kind, r.counted, r.external_id FROM raw_inputs r JOIN sources src ON src.id = r.source_id "
            "WHERE r.id = ?",
            [self.raw_id],
        )
        self.kind: str | None = found["kind"] if found else None
        self.size: dict[str, float] | None = kept(found["counted"]).size if found else None
        # what it's one of on any device that reads it: a calendar's event, or a to-do app's; not a letter of your mail,
        # which can say several things
        self.read: str | None = None
        if self.kind not in (None, "upload", *MAIL_KINDS) and found is not None and found["external_id"]:
            of = found["external_id"]
            self.read = copies.event_key(of) if self.kind in CALENDARS else f"{self.kind}:{of}"

    def back(self, fields: Fields) -> dict[str, Any] | None:
        """The event a calendar has again after it left with one (commands/copies.py): it and the prep that went with
        it, and the alert it was last read with."""
        ctx = self.ctx
        if self.kind not in CALENDARS or self.suggestion["command"] != "add":
            return None
        item_id = returning(ctx.conn, ctx.settings, ctx.user_id, ctx.now_utc, self.raw_id, fields)
        if item_id is None:
            return None
        item = ctx.db.fetch("items", {"id": item_id})
        assert item is not None
        read = (last_read(ctx.conn, item_id) or {}).get("alert_min", -1)
        return {"items": [item_id, *copies.left_with(ctx, item)], "alert": read}

    def marks(self, item_id: int) -> dict[str, bool]:
        """Timed or a whole day, free or busy, as it last said of the event."""
        return marks_of(said_before(self.ctx.conn, self.raw_id, item_id, self.suggestion["id"]))

    def named(self, item_id: int | None = None) -> str | None:
        """What it last called what it made: an exam's own name, not its prep's."""
        earlier = one(
            self.ctx.conn,
            "SELECT input FROM suggestions WHERE raw_input_id = ? AND id != ? AND status = 'accepted' "
            "AND (? IS NULL OR item_id = ?) ORDER BY id DESC",
            [self.raw_id, self.suggestion["id"], item_id, item_id],
        )
        return json.loads(earlier["input"]).get("title") if earlier else None

    def notes(self) -> str | None:
        return source_said(self.ctx.conn, self.raw_id).get("notes")

    def told(self) -> dict[str, Any]:
        """All of it, for your other devices, as `Told` has it."""
        said: dict[str, Any] = {"kind": self.kind, "size": self.size, "read": self.read}
        fields = json.loads(self.suggestion["input"])
        if self.suggestion["command"] == "add":
            return said | {"back": self.back(fields)}
        if self.suggestion["command"] == "edit" and fields.get("id"):
            of = fields["id"]
            return said | {"marks": self.marks(of), "named": self.named(of), "notes": self.notes()}
        return said


class Told(Origin):
    """The same, as the device that read it said."""

    def __init__(self, said: dict[str, Any]) -> None:
        self.said, self.raw_id = said, None
        self.kind, self.size, self.read = said.get("kind"), said.get("size"), said.get("read")

    def back(self, fields: Fields) -> dict[str, Any] | None:
        return self.said.get("back")

    def marks(self, item_id: int) -> dict[str, bool]:
        return self.said.get("marks") or marks_of({})

    def named(self, item_id: int | None = None) -> str | None:
        return self.said.get("named")

    def notes(self) -> str | None:
        return self.said.get("notes")


def origin_of(ctx: Ctx, suggestion: dict[str, Any]) -> Origin:
    said = suggestion.get("origin")
    return Told(json.loads(said)) if said else Origin(ctx, suggestion)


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


def write_asked(ctx: Ctx) -> Callable[[int, Fields], None]:
    """Writes a suggestion where it is: among this device's own, or the cards of another's."""

    def write(suggestion_id: int, fields: Fields) -> None:
        here = ctx.db.fetch("suggestions", {"id": suggestion_id}) is not None
        ctx.db.update("suggestions" if here else "cards", {"id": suggestion_id}, fields)

    return write
