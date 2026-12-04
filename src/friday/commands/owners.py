"""Whose a task is, said with its name wherever it's shown (4 Dec, the user, asked why "Prep: CS Final" but only "Prep"
for Math and Chem: "every subtask should have the name of the associated project with it regardless of how it was
added"; "everything should have the associated project/exam name with it"). A step's project (the top of its chain),
or the exam a prep is for (as the Projects page pairs them: commands/exams.linked_prep). Shown, not stored: what you
named it stays as you typed it, and a project or exam renamed is said so everywhere at once.

"Prep" for CS Final reads "Prep: CS Final"; a name already saying it ("Prep: CS Final") is left as it is."""

from friday.commands.registry import Ctx
from friday.core.db import rows
from friday.core.items import Item


def named(title: str, owner: str | None) -> str:
    """`title`, then its project's or exam's name after a colon, unless it already says it."""
    if not owner or owner.strip().lower() in title.lower():
        return title
    return f"{title}: {owner.strip()}"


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
