"""Whose a task is, said with its name wherever it's shown (4 Dec, the user, asked why "Prep: CS Final" but only "Prep"
for Math and Chem: "every subtask should have the name of the associated project with it regardless of how it was
added"; "everything should have the associated project/exam name with it"). A step's project (the top of its chain),
or the exam a prep is for (as the Projects page pairs them: commands/exams.linked_prep). Shown, not stored: what you
named it stays as you typed it, and a project or exam renamed is said so everywhere at once.

"Prep" for CS Final reads "Prep: CS Final"; a name already saying it ("Prep: CS Final") is left as it is."""

import re
from collections.abc import Callable, Mapping

from friday.commands.registry import Ctx
from friday.core.dates import day_words
from friday.core.db import rows
from friday.core.items import Item
from friday.core.time import parse_utc, to_local


def named(title: str, owner: str | None) -> str:
    """`title`, then its project's or exam's name after a colon, unless it already says it."""
    name = (owner or "").strip()
    return title if not name or says(title, name) else f"{title}: {name}"


def says(title: str, name: str) -> bool:
    """Whether a title has the name as words of its own, in any capitals (24 Dec, the audit: "Email Sam", a step of
    "AI", was shown without it, "ai" being in "email"). The web's `named` (lib/format.ts) says the same."""
    return re.search(rf"(?<![^\W_]){re.escape(name)}(?![^\W_])", title, re.IGNORECASE) is not None


def owners(ctx: Ctx) -> dict[int, str]:
    """Each step's project and each prep's exam, by item id; worked out once a question."""
    key = "owners"
    if key in ctx.memo:
        return ctx.memo[key]
    found: dict[int, str] = {}
    by_id = {
        r["id"]: r for r in rows(ctx.conn, "SELECT id, parent_id, title FROM items WHERE user_id = ?", [ctx.user_id])
    }
    for item_id, row in by_id.items():
        top, seen = row, {item_id}
        while top["parent_id"] is not None and top["parent_id"] in by_id and top["parent_id"] not in seen:
            seen.add(top["parent_id"])
            top = by_id[top["parent_id"]]
        if top["id"] != item_id:
            found[item_id] = top["title"]
    from friday.commands.exams import gathered, linked_prep  # the Projects page's pairing, imported where it's used

    events, work, waits = gathered(ctx)
    titles = {e.id: e.title for e in events if e.id is not None}
    for exam_id, preps in linked_prep(events, work, waits).items():
        for prep in preps:
            if exam_id in titles:
                found.setdefault(prep, titles[exam_id])
    ctx.memo[key] = found
    return found


def owner_of(ctx: Ctx, item: Item) -> str | None:
    """Its project or exam, looked up only for what can have one (a step, exam prep): the rest of a thousand to-dos
    coming in from a service asks nothing (4 Dec: every item's view worked out every exam's prep, and the contract's
    thousand to-dos came in too slowly)."""
    if item.parent_id is None and item.preset != "Exam prep":
        return None
    return owners(ctx).get(item.id or 0)


def shown(ctx: Ctx, item: Item) -> str:
    """The name a task is shown by: its own, with whose it is."""
    return named(item.title, owner_of(ctx, item))


def hours_by_name(ctx: Ctx, hours: Mapping[int, float]) -> dict[str, float]:
    """Hours by each item's name, two of one name told apart by their tag, project or exam, else by their due, else by
    their number. Every answer that gives late work by name asks this (23 Dec, the audit: keyed by title alone, two
    late "Lab report"s were one, with the hours of the last)."""
    marks = ",".join("?" * len(hours))
    found = {
        r["id"]: r
        for r in rows(
            ctx.conn,
            "SELECT i.id, i.title, i.parent_id, i.preset, COALESCE(i.due_utc, p.due_utc) AS due_utc, a.name AS area "
            "FROM items i LEFT JOIN items p ON p.id = i.parent_id LEFT JOIN areas a ON a.id = i.area_id "
            f"WHERE i.id IN ({marks})",  # noqa: S608 (?s)
            list(hours),
        )
    }
    of_name: dict[str, list[int]] = {}
    for item_id in hours:
        of_name.setdefault(found[item_id]["title"] if item_id in found else f"T{item_id}", []).append(item_id)
    out = {}
    for title, ids in of_name.items():
        for item_id, said in zip(ids, told_apart(ctx, title, [found.get(i) for i in ids], ids), strict=True):
            out[said] = hours[item_id]
    return out


def told_apart(ctx: Ctx, title: str, same: list[dict | None], ids: list[int]) -> list[str]:
    if len(ids) == 1:
        return [title]
    whose = owners(ctx) if any(r and (r["parent_id"] or r["preset"] == "Exam prep") for r in same) else {}
    ways: list[Callable[[dict], str | None]] = [
        lambda r: whose.get(r["id"]),
        lambda r: r["area"],
        lambda r: f"due {day_words(to_local(parse_utc(r['due_utc']), ctx.tz))}" if r["due_utc"] else None,
    ]
    for way in ways:
        marks = [way(r) if r else None for r in same]
        if None not in marks and len(set(marks)) == len(marks):
            return [named(title, m) if way is ways[0] else f"{title} ({m})" for m in marks]
    return [f"{title} (T{i})" for i in ids]
