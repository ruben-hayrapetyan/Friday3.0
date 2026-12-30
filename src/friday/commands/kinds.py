"""Kinds (presets) you add and delete (M12b). Deleting moves what used the kind to another one: its items, series,
priority place and buffer; a calendar reading into it goes back to deciding per event."""

import dataclasses
import json
import sqlite3
from typing import Any

from friday.api.commands import Changed, KindAddInput, KindRemoveInput
from friday.commands.asked import write_asked
from friday.commands.fields import update_item
from friday.commands.items import of_kind
from friday.commands.project_steps import keep_rest
from friday.commands.registry import Ctx, command
from friday.commands.settings import write_setting
from friday.commands.writer import Writer
from friday.core.db import one, rows
from friday.core.guess import kind_there
from friday.core.items import FieldError
from friday.core.rows import item_from_row
from friday.core.rule_text import presets_in
from friday.planner.elsewhere import ASKED
from friday.planner.store import load_settings

READ_INTO = ("Assignment", "Exam prep", "Class", "Exam", "Event")  # calendars and mail are read into these
# And Friday makes these itself, by their names (23 Dec, the audit: with Project deleted, a project from a template
# ended in "no preset named 'Project'"). web/src/settings/TagsKinds.tsx offers no Delete for either list.
MADE_AS = {"Project": "projects", "Goal": "ongoing projects", "Routine": "meals and breaks"}


def presets_json(ctx: Ctx) -> dict[str, Any]:
    return {name: p.model_dump(exclude_none=True) for name, p in ctx.settings["presets"].items()}


@command("kind_add")
def kind_add(ctx: Ctx, inp: KindAddInput) -> Changed:
    """A new kind, starting as a copy of one you have."""
    presets, name = presets_json(ctx), inp.name.strip()
    if not name or name.lower() in (p.lower() for p in presets):
        raise FieldError("name", f"there is already a kind called {name}" if name else "give it a name")
    if inp.like not in presets:
        raise FieldError("like", f"no kind called {inp.like}")
    write_setting(ctx, "presets", presets | {name: presets[inp.like]})
    return Changed(message=f"Added {name}")


@command("kind_remove", affects_plan=True)
def kind_remove(ctx: Ctx, inp: KindRemoveInput) -> Changed:
    """Delete a kind; what used it moves to `move_to`."""
    presets = presets_json(ctx)
    if inp.name not in presets:
        raise FieldError("name", f"no kind called {inp.name}")
    if inp.name in READ_INTO:
        raise FieldError("name", f"calendars and mail are read into {inp.name}, so it stays")
    if inp.name in MADE_AS:
        raise FieldError("name", f"Friday makes {MADE_AS[inp.name]} of this kind, so {inp.name} stays")
    if inp.move_to not in presets or inp.move_to == inp.name:
        raise FieldError("move_to", "pick another kind for what used it")
    # one kind or several ("no errands or chores after 8pm" names both; audit, 12 Nov: that one was left naming none)
    bound = [r.name for r in ctx.settings["rules"] if inp.name in presets_in(r.scope)]
    if bound:
        raise FieldError("name", f"the rule {bound[0]} is about {inp.name}; change or delete it first")
    if ctx.settings["presets"][inp.move_to].when == "fixed" and has_to_dos(ctx, inp.name):
        raise FieldError("move_to", f"{inp.move_to} is for things at a set time; pick another kind for its to-dos")
    moved = move_items(ctx, inp.name, inp.move_to)
    drop_mentions(ctx, inp.name)
    write_setting(ctx, "presets", {k: v for k, v in presets.items() if k != inp.name})
    return Changed(message=f"Deleted {inp.name}" + (f"; {moved} moved to {inp.move_to}" if moved else ""))


def without_removed(conn: sqlite3.Connection, now_utc: int, user_id: int = 1) -> None:
    """What another device's removing a kind left here (25 Dec, change 1): what only this one has, a calendar reading
    into it and what waits in its Inbox; and what was made of that kind here before it was heard of. It's of the
    nearest kind there is."""
    ctx = Ctx(conn, Writer(conn, user_id), now_utc, "job", user_id, load_settings(conn, user_id))
    used = "SELECT preset FROM items WHERE user_id = ? UNION SELECT json_extract(template, '$.preset') FROM series " \
           "WHERE user_id = ? UNION SELECT json_extract(input, '$.preset') FROM suggestions WHERE user_id = ? AND " \
           "status = 'pending' UNION SELECT json_extract(config, '$.kind') FROM sources WHERE user_id = ? AND " \
           "kind IN ('gcal', 'mac')"  # fmt: skip
    for (name,) in conn.execute(used, [user_id] * 4).fetchall():
        if name and name != "auto" and name not in ctx.settings["presets"]:
            move_items(ctx, name, kind_there(name, ctx.settings["presets"]))
            drop_mentions(ctx, name)


def has_to_dos(ctx: Ctx, name: str) -> bool:
    """Whether anything open of this kind has no set time: a to-do, or one that repeats."""
    open_ones = one(ctx.conn, "SELECT id FROM items WHERE user_id = ? AND preset = ? AND status = 'todo' "
                              "AND when_kind != 'fixed' LIMIT 1", [ctx.user_id, name])  # fmt: skip
    series = rows(ctx.conn, "SELECT template FROM series WHERE user_id = ? AND active = 1", [ctx.user_id])
    templates = [json.loads(s["template"]) for s in series]
    return open_ones is not None or any(
        t.get("preset") == name and t.get("when_kind", t.get("when")) != "fixed" for t in templates
    )


def move_items(ctx: Ctx, name: str, move_to: str) -> int:
    """Its items, series and suggestions waiting in the inbox; returns how many items. An open to-do takes the new
    kind's ways as it does when you change its kind yourself (`of_kind`); one that's done stays as it was, and so do
    a repeat's times, which follow the repeat's own settings. A project's "More on" step then gives or takes what its
    steps' lengths changed by, as when you change one's kind (24 Dec, the audit: they came to more than the project)."""
    found = rows(ctx.conn, "SELECT * FROM items WHERE user_id = ? AND preset = ?", [ctx.user_id, name])
    for r in found:
        if r["status"] == "todo" and r["when_kind"] != "fixed" and r["series_id"] is None:
            item = item_from_row(r)
            update_item(ctx, item, dataclasses.replace(of_kind(ctx, item, move_to, {}), preset=move_to))
        else:
            ctx.db.update("items", {"id": r["id"]}, {"preset": move_to})
    for project in sorted({r["parent_id"] for r in found if r["parent_id"] is not None}):
        keep_rest(ctx, project)
    for s in rows(ctx.conn, "SELECT id, template FROM series WHERE user_id = ?", [ctx.user_id]):
        template = json.loads(s["template"])
        if template.get("preset") == name:
            ctx.db.update("series", {"id": s["id"]}, {"template": json.dumps(template | {"preset": move_to})})
    for s in rows(ctx.conn, f"SELECT id, input FROM {ASKED} WHERE user_id = ? AND status = 'pending'", [ctx.user_id]):
        fields = json.loads(s["input"])
        if fields.get("preset") == name:
            write_asked(ctx)(s["id"], {"input": json.dumps(fields | {"preset": move_to})})
    return len(found)


def drop_mentions(ctx: Ctx, name: str) -> None:
    """Its place in the priority order, its buffer and any calendar reading into it."""
    if name in ctx.settings["kind_order"]:
        write_setting(ctx, "kind_order", [k for k in ctx.settings["kind_order"] if k != name])
    rules = [r.model_dump() for r in ctx.settings["rules"]]
    for r in rules:
        r["params"].get("by_preset", {}).pop(name, None)
    if rules != [r.model_dump() for r in ctx.settings["rules"]]:
        write_setting(ctx, "rules", rules)
    for s in rows(
        ctx.conn, "SELECT id, config FROM sources WHERE user_id = ? AND kind IN ('gcal', 'mac')", [ctx.user_id]
    ):
        config = json.loads(s["config"])
        if config.get("kind") == name:
            ctx.db.update("sources", {"id": s["id"]}, {"config": json.dumps(config | {"kind": None})})
