"""How much work an assignment's instructions say it is, counted on this computer (change 7, 24 Dec, the user: "Friday
counts problems, pages, words and chapters itself. Nothing new is sent"; estimate/instructions.py counts). Canvas's are
read by integrations/instructions.py, a calendar link's with its events (ingest/ics.py).

Only the count is kept, on what the source brought (raw_inputs.counted): the instructions are never stored, logged,
answered or sent. A to-do whose own title and notes say no size has its instructions' (`size_there`), and one whose
length is Friday's to decide is given it again when they change (`decide_again`)."""

import contextlib
import json
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, replace
from typing import Any

from friday.commands.registry import run
from friday.core import numbers
from friday.core.db import rows
from friday.core.items import FieldError
from friday.core.time import format_utc
from friday.estimate.instructions import work_in
from friday.estimate.size import size_of
from friday.planner.store import kv_get, kv_set

SIZES = "sizes_of"  # kv: by device, the size of each to-do whose instructions it read, for the others


@dataclass(frozen=True)
class Counted:
    """What's kept of one assignment's instructions, as JSON without what's None."""

    size: dict[str, float] | None = None  # {"problems": 9, "pages": 14}; {}: they don't say; None: not read yet
    at: list[int] | None = None  # its course and assignment in Canvas while it's open there: where to ask
    changed: str | None = None  # when Canvas says it last changed, as last seen
    of: str | None = None  # and as it was when counted: another since, and they're asked for again
    again: str | None = None  # not asked for before then (UTC)
    told: list[int] | None = None  # the to-dos given a length from this size: an Undo of it stands


# ---- kept on what the source brought ----


def kept(counted: str | None) -> Counted:
    return Counted(**json.loads(counted)) if counted else Counted()


def change(conn: sqlite3.Connection, raw_id: int, **said: Any) -> tuple[Counted, Counted]:
    """What's kept of one's instructions, with what's `said` now; as it was and as it is."""
    before = kept(conn.execute("SELECT counted FROM raw_inputs WHERE id = ?", [raw_id]).fetchone()[0])
    now = replace(before, **said)
    if now != before:
        text = json.dumps({k: v for k, v in asdict(now).items() if v is not None})
        conn.execute("UPDATE raw_inputs SET counted = ? WHERE id = ?", [text, raw_id])
    return before, now


def keep_size(conn: sqlite3.Connection, raw_id: int, size: dict[str, float], **said: Any) -> bool:
    """The size its instructions say now; whether that's another than before (one that never said any, still not)."""
    before, _ = change(conn, raw_id, size=size, **said)
    changed = size != (before.size or {})
    if changed:
        change(conn, raw_id, told=None)
    return changed


def note_open(
    conn: sqlite3.Connection, source_id: int, there: Mapping[str, tuple[int, int, str | None]], today: str
) -> None:
    """Where the instructions of each to-do open in Canvas are, by its id there: its course, its assignment and when it
    last changed (where Canvas doesn't say, it may have each day). One done or gone there is asked for no more."""
    found = rows(conn, "SELECT id, external_id, counted FROM raw_inputs WHERE source_id = ? AND status != 'ignored'",
                 [source_id])  # fmt: skip
    for r in found:
        if (its := there.get(r["external_id"])) is not None:
            course, assignment, changed = its
            change(conn, r["id"], at=[course, assignment], changed=changed or today)
        elif r["counted"]:
            change(conn, r["id"], at=None)


def to_read(conn: sqlite3.Connection, source_id: int, now_utc: int) -> list[dict[str, Any]]:
    """What the source brought whose instructions are to be asked for now: never read, or changed since."""
    out = []
    for r in rows(conn, "SELECT id, external_id, title, counted FROM raw_inputs WHERE source_id = ? AND "
                  "counted IS NOT NULL AND status != 'ignored' ORDER BY id", [source_id]):  # fmt: skip
        c = kept(r["counted"])
        if c.at and (c.size is None or c.of != c.changed) and (c.again or "") <= format_utc(now_utc):
            out.append(r | {"course": c.at[0], "assignment": c.at[1], "changed": c.changed})
    return out


def count_read(conn: sqlite3.Connection, r: dict[str, Any], instructions: str, again_utc: int) -> bool:
    """One's instructions as Canvas has them (`r`, of `to_read`), counted and let go of; whether they say another size
    than before."""
    size = work_in(instructions, r["title"], quiz=r["external_id"].startswith("quiz:"))
    return keep_size(conn, r["id"], size, of=r["changed"], again=format_utc(again_utc))


def ask_later(conn: sqlite3.Connection, found: Iterable[dict[str, Any]], at_utc: int) -> None:
    for r in found:
        change(conn, r["id"], again=format_utc(at_utc))


# ---- the to-dos they're of ----

# What a source brought, and the to-do it made or you had already (as suggesting.made_items finds them)
BROUGHT = (
    "FROM raw_inputs r JOIN sources src ON src.id = r.source_id JOIN suggestions s ON s.raw_input_id = r.id "
    "JOIN items i ON i.id = CASE WHEN s.status = 'accepted' THEN s.item_id ELSE s.duplicate_of END "
    "WHERE r.counted IS NOT NULL AND s.status IN ('accepted', 'superseded')"
)


def size_there(conn: sqlite3.Connection, item_id: int | None) -> dict[str, float]:
    """The size a to-do's instructions say; {} with none, or none that say."""
    if not item_id:
        return {}
    found = conn.execute(f"SELECT r.counted {BROUGHT} AND i.id = ? ORDER BY s.id DESC", [item_id])
    read_here = next((size for (counted,) in found if (size := kept(counted).size)), {})
    return read_here or read_elsewhere(conn).get(item_id, {})


def sizes_there(conn: sqlite3.Connection, user_id: int) -> dict[int, dict[str, float]]:
    """`size_there` of every to-do whose instructions say, finished ones too: lengths are learned from those."""
    return read_elsewhere(conn, user_id) | sizes_here(conn, user_id)


def sizes_here(conn: sqlite3.Connection, user_id: int) -> dict[int, dict[str, float]]:
    found = conn.execute(f"SELECT i.id, r.counted {BROUGHT} AND i.user_id = ? ORDER BY s.id", [user_id])
    return {item_id: size for item_id, counted in found if (size := kept(counted).size)}


def read_elsewhere(conn: sqlite3.Connection, user_id: int = 1) -> dict[int, dict[str, float]]:
    """The sizes another device of yours read (26 Dec, change 1: a phone's page has no Canvas, and guessed two hours for
    what the laptop knew was five)."""
    said = kv_get(conn, SIZES, {}, user_id) or {}
    return {int(item_id): size for device in sorted(said, key=int) for item_id, size in said[device].items()}


def tell_sizes(conn: sqlite3.Connection, user_id: int = 1) -> None:
    """The sizes this device read, for the others: written where they aren't so yet. Each says only its own: of two
    computers that read one assignment at different times, neither writes over the other's."""
    mine, said = str(numbers.device(conn)), kv_get(conn, SIZES, {}, user_id) or {}
    here = {str(item_id): size for item_id, size in sorted(sizes_here(conn, user_id).items())}
    if here != said.get(mine, {}):
        kv_set(conn, SIZES, {k: v for k, v in (said | {mine: here}).items() if v}, user_id)


def decide_again(conn: sqlite3.Connection, now_utc: int, user_id: int) -> int:
    """Each open to-do whose length is Friday's, and not yet from the size its instructions say now, decided again, as
    when its own words change (items.friday_decides): a command of the source's, so it's in the log and can be undone,
    and undone it stays. A length of yours never changes, and its own words go first. Returns how many."""
    found = rows(
        conn,
        f"SELECT r.id AS raw_id, r.counted, src.name, i.id, i.title, i.notes, i.estimate_detail {BROUGHT} "
        "AND i.user_id = ? AND i.status = 'todo' AND i.when_kind <> 'fixed' AND i.amount = 'fixed' "
        "AND i.preset IS NOT 'Exam prep' "
        "AND i.duration_source IN ('estimate', 'preset') AND i.duration_units = i.friday_estimate_units ORDER BY s.id",
        [user_id],
    )
    changed = 0
    for row in found:
        its, from_size = kept(row["counted"]), json.loads(row["estimate_detail"] or "{}").get("size") or {}
        if its.size is None or row["id"] in (its.told or []) or size_there(conn, row["id"]) == from_size:
            continue
        if size_of(row["title"], row["notes"] or ""):
            continue
        with contextlib.suppress(FieldError):  # one that can't be changed now stays as it is
            asked = {"id": row["id"], "duration_min": None}
            run(conn, "edit", asked, now_utc=now_utc, actor=f"sync:{row['name']}", user_id=user_id, provisional=False)
            changed += 1
        change(conn, row["raw_id"], told=[*(its.told or []), row["id"]])
    return changed
