"""What the timer says about a planned block that has passed (5 Nov: the Inbox asked "did you do it?" of CS A4
Complete while its timer ran, and of everything else planned that evening). Timed time is accounted for: a block of
the timed task is what the sitting replaces, and a block mostly under other things' sittings didn't happen, as you
were doing those. Neither is asked about or counted done; the review, the plan's assumed progress and the calendar
all go by this. A task that runs by itself (laundry) needs you only at its start, so timing it covers nothing else,
and its own block isn't covered by what you timed meanwhile.

Hours you logged afterwards are a sitting as timed ones are (24 Dec, the audit: they were added to the block they were
logged over, which was assumed done too, so two hours were four and the rest of the essay left the plan). An answer
about a block (`block_key`) is that block's, not a sitting."""

import sqlite3
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

from friday.core.time import format_utc, parse_utc

Sitting = tuple[int, int, int]  # item id, start, end (UTC minutes)

# What a sitting is, of the progress recorded: timed, logged, or said to have happened in a review.
IS_SITTING = (
    "(source = 'timer' OR (source IN ('retro', 'review') AND block_key IS NULL)) AND start_utc IS NOT NULL "
    "AND end_utc IS NOT NULL"
)

OWN = "own"  # a sitting of the block's own task over it: the sitting is what happened there
OTHER = "other"  # other things timed over at least half of it: it wasn't done


def timed_over(
    item_id: int, start: int, end: int, sittings: Sequence[Sitting], background: Collection[int] = ()
) -> str | None:
    """OWN when a sitting of the block's task overlaps it, OTHER when sittings of other things that need you cover at
    least half of it, else None: Friday can't tell, so it asks (or counts it done)."""
    if any(i == item_id and s < end and e > start for i, s, e in sittings):
        return OWN
    if item_id in background or end <= start:
        return None
    covered = covered_minutes(start, end, [(s, e) for i, s, e in sittings if i not in background])
    return OTHER if 2 * covered >= end - start else None


def is_sitting(row: Mapping[str, Any]) -> bool:
    """`IS_SITTING`, of a row already read."""
    said = row["source"] == "timer" or (row["source"] in ("retro", "review") and row["block_key"] is None)
    return bool(said and row["start_utc"] and row["end_utc"])


def recorded_spans(found: Iterable[Mapping[str, Any]]) -> list[tuple[int, int]]:
    """When the work recorded in these rows was done, as they say it: a block half done, its first half; nothing of one
    not done, nor of what the night only assumed."""
    out = []
    for r in found:
        if r["start_utc"] and r["end_utc"] and r["source"] != "assumed" and r["minutes"] > 0:
            start = parse_utc(r["start_utc"])
            out.append((start, min(parse_utc(r["end_utc"]), start + r["minutes"])))
    return out


def uncovered(start: int, end: int, spans: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    """The parts of `start`…`end` that none of the spans cover, in order."""
    out, reach = [], start
    for s, e in sorted(spans):
        if s > reach and reach < end:
            out.append((reach, min(s, end)))
        reach = max(reach, e)
    return [*out, (reach, end)] if reach < end else out


def covered_minutes(start: int, end: int, spans: Iterable[tuple[int, int]]) -> int:
    """How much of `start`…`end` the spans cover, each minute once (two timers at once don't count it twice)."""
    clipped = sorted((max(s, start), min(e, end)) for s, e in spans if s < end and e > start)
    total, reach = 0, start
    for s, e in clipped:
        if e > reach:
            total += e - max(s, reach)
            reach = e
    return total


def with_running(found: Iterable[Sitting], running: Iterable[tuple[int, int]], now: int) -> list[Sitting]:
    """Finished sittings and the timers running now (item id, start), each running one so far."""
    return [*found, *((item_id, since, now) for item_id, since in running if since < now)]


def sittings_between(
    conn: sqlite3.Connection, user_id: int, lo: int, hi: int, now: int, only_timed: bool = False
) -> list[Sitting]:
    """Every sitting touching `lo`…`hi`, the running timers included up to `now`; `only_timed`, not those you logged."""
    which = IS_SITTING + (" AND source = 'timer'" if only_timed else "")
    found = [
        (r["item_id"], parse_utc(r["start_utc"]), parse_utc(r["end_utc"]))
        for r in conn.execute(
            f"SELECT item_id, start_utc, end_utc FROM progress WHERE user_id = ? AND {which} "
            "AND start_utc < ? AND end_utc > ?",
            [user_id, format_utc(hi), format_utc(lo)],
        )
    ]
    running = [
        (r["item_id"], parse_utc(r["start_utc"]))
        for r in conn.execute("SELECT item_id, start_utc FROM timer WHERE user_id = ?", [user_id])
    ]
    return with_running(found, running, now)


def background_ids(conn: sqlite3.Connection, user_id: int) -> set[int]:
    """The tasks that run by themselves once started."""
    found = conn.execute("SELECT id FROM items WHERE user_id = ? AND background = 1", [user_id])
    return {r["id"] for r in found}
