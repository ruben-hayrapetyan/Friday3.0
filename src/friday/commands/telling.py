"""`item.done`, posted to your webhooks (DESIGN §22.8) however a task was finished: read off what the command changed,
not off which command it was (23 Dec, the audit: only `done` posted it, so one ticked off with the timer's check, in the
Review, with its project or in Todoist was done with nothing told)."""

from friday.api.commands import ItemResult
from friday.commands.fields import item_out
from friday.commands.registry import Ctx, dump
from friday.notify import webhooks
from friday.planner.store import load_item


def tell_done(ctx: Ctx) -> None:
    """Each item the command just saved marked done, as `done` answers it: {"item": …}."""
    hooks = ctx.settings["webhooks"]
    if not any("item.done" in h.events for h in hooks):
        return
    ticked = [
        c["key"]["id"]
        for c in ctx.db.changes
        if c["table"] == "items" and c["op"] == "update" and c["before"]["status"] != "done" == c["after"]["status"]
    ]
    for item_id in dict.fromkeys(ticked):
        item = load_item(ctx.conn, item_id, ctx.user_id)
        if item is not None and item.status == "done":
            webhooks.fire(hooks, "item.done", dump(ItemResult(item=item_out(ctx, item))))
