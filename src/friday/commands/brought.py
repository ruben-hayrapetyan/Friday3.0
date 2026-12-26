"""The to-dos this device brought in, told to your other devices (26 Dec, change 1): where each came from, and how much
work its instructions say it is. A phone's page reads no Canvas, calendar or mail itself: it guessed two hours for what
the laptop knew was five, and found nothing to go over again (commands/checking.py)."""

import sqlite3

from friday.commands.checking import made_from_here
from friday.commands.sizes import sizes_here
from friday.core import numbers
from friday.core.db import rows
from friday.planner.elsewhere import BROUGHT_IN
from friday.planner.store import kv_get, kv_set


def tell_brought(conn: sqlite3.Connection, user_id: int = 1) -> None:
    """Written where it isn't so yet: the ones still to do, and the finished ones with a size, which lengths are learned
    from. One finished stays in it till there's something else to say. Each device says only its own: of two computers
    that read one assignment at different times, neither writes over the other's."""
    mine, said = str(numbers.device(conn)), kv_get(conn, BROUGHT_IN, {}, user_id) or {}
    to_do = "SELECT id FROM items WHERE user_id = ? AND status = 'todo' AND when_kind != 'fixed'"
    open_now = {r["id"] for r in rows(conn, to_do, [user_id])}
    came, sizes = made_from_here(conn, user_id), sizes_here(conn, user_id)
    here = {
        str(n): ({"from": came[n]} if n in came else {}) | ({"size": sizes[n]} if n in sizes else {})
        for n in sorted((came.keys() & open_now) | sizes.keys())  # one you had already has the size and no source
    }
    before = said.get(mine, {})
    if any(before.get(n) != of for n, of in here.items()) or {int(n) for n in before.keys() - here.keys()} & open_now:
        kv_set(conn, BROUGHT_IN, {k: v for k, v in (said | {mine: here}).items() if v}, user_id)
