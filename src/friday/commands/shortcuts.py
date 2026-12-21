"""Friday's shortcuts (21 Dec, approved: UI/shortcuts/index.html): the keys from any app are the Mac app's to register;
it says which it couldn't take and why, and Settings → Shortcuts says so on their rows."""

import json

from friday.api.commands import Changed, ShortcutsReport
from friday.api.types import Empty
from friday.commands.registry import Ctx, command, query
from friday.planner.store import kv_get

TAKEN = "shortcuts_taken"


@command("shortcuts_report", logged=False)  # a reading, like the phone link's: nothing to undo
def shortcuts_report(ctx: Ctx, inp: ShortcutsReport) -> Changed:
    """Which keys from any app the Mac app couldn't take, and why: your Mac uses it or another app holds it."""
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": TAKEN}, {"value": json.dumps(inp.model_dump()["taken"])})
    return Changed(message="Noted")


@query("shortcuts_taken")
def shortcuts_taken(ctx: Ctx, inp: Empty) -> dict[str, str]:
    """The keys from any app the Mac app couldn't take, by action, and why; only of the keys they are now, never of
    ones changed or switched off since."""
    kept = ctx.settings["shortcuts"]
    said = kv_get(ctx.conn, TAKEN, {}, ctx.user_id) if kept.anywhere else {}
    return {action: t["why"] for action, t in said.items() if t["key"] == getattr(kept, action)}
