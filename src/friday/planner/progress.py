"""Progress and remaining work (DESIGN §8). Recorded progress is summed from rows; nothing is inferred silently,
except that today's unreviewed past blocks count while `assume_unreviewed = done`, until the review settles them.

What's left is decided here alone (`stand`): the details, the plan, the Now bar and the phone all ask it (24 Dec,
change 7).
"""

import dataclasses
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from friday.core.db import rows
from friday.core.items import Item, amount_units
from friday.core.left import Range, still_to_do
from friday.core.time import UNIT_MIN, parse_utc

UNSURE = 1.8  # each way, of a length Friday decided before it said how sure it is (24 Dec)
MOST_TIMED = 1 / 3  # with less of "half done" than this timed, most of it wasn't: the time says nothing of how long
AHEAD = 48  # quarter hours of a sitting `left_after` looks ahead: 12 hours


@dataclass(frozen=True)
class Done:
    """What's recorded as done of an item. Your progress slider sets how much is done as of then, and at 0 (Start over)
    nothing of it is; what's timed after adds to it."""

    minutes: int = 0  # in all, as the slider and what came since add up (`recorded_minutes`)
    timed: int = 0  # really worked, timed or logged or said in a review, since the last Start over
    assumed: int = 0  # taken as done, a block of it gone by untimed, since you last said how much is done
    said: int | None = None  # the minutes "half done" came to when you said it
    said_at: int = 0  # how much was timed by then
    timed_last: bool = False  # the last thing known of it is that you worked on it
    timing: bool = False  # it's being timed now

    def worked(self, minutes: int) -> "Done":
        return dataclasses.replace(self, minutes=self.minutes + minutes, timed=self.timed + minutes, timed_last=True)

    def taken_as_done(self, minutes: int) -> "Done":
        return dataclasses.replace(
            self, minutes=self.minutes + minutes, assumed=self.assumed + minutes, timed_last=False
        )

    def says(self, minutes: int) -> "Done":
        """You said how much is done, now."""
        if minutes <= 0:
            return Done(timing=self.timing)
        return dataclasses.replace(self, minutes=minutes, assumed=0, said=minutes, said_at=self.timed)


NOTHING = Done()


@dataclass(frozen=True)
class Stand:
    """Where an item stands, in minutes: what its details say, and what the plan gives it."""

    done: int
    left: int | None  # None: open-ended
    whole: int | None  # how long it takes in all: a fixed length's
    least: int | None = None  # two times in three the whole is between these; None: yours, or not known
    most: int | None = None
    share: float | None = None  # how much of it is done as you said, moved on by what you did since; None: not said
    timed: int = 0


def recorded_minutes(progress: list[dict[str, Any]]) -> int:
    """The latest slider row sets the total at its time; every other row adds to it."""
    total = 0
    for row in sorted(progress, key=lambda r: (r["created_utc"], r["id"])):
        total = row["minutes"] if row["source"] == "slider" else total + row["minutes"]
    return total


def slid_since(progress: Iterable[Mapping[str, Any]], start_utc: int) -> bool:
    """Whether the slider was moved after a block began: it sets the total as of then, so the block is in it."""
    return any(r["source"] == "slider" and parse_utc(r["created_utc"]) > start_utc for r in progress)


def progress_rows(conn: sqlite3.Connection, user_id: int = 1) -> dict[int, list[dict[str, Any]]]:
    out: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in rows(conn, "SELECT * FROM progress WHERE user_id = ?", [user_id]):
        out[row["item_id"]].append(row)
    return out


def minutes_by_item(conn: sqlite3.Connection, user_id: int = 1) -> dict[int, int]:
    return {item_id: recorded_minutes(found) for item_id, found in progress_rows(conn, user_id).items()}


def remaining_minutes(item: Item, done_minutes: int) -> int | None:
    """What's left of the item's amount (its ideal for elastic items); None for open items."""
    if item.amount == "open":
        return None
    amount = item.ideal_units if item.amount == "elastic" else amount_units(item)
    return max(0, (amount or 0) * UNIT_MIN - done_minutes)


def done_of(progress: Iterable[Mapping[str, Any]]) -> Done:
    """What an item's progress rows come to."""
    out = NOTHING
    for row in sorted(progress, key=lambda r: (r["created_utc"], r["id"])):
        if row["source"] == "slider":
            out = out.says(row["minutes"])
        elif row["source"] == "assumed":
            out = out.taken_as_done(row["minutes"])
        else:
            out = out.worked(row["minutes"])
    return out


def done_by_item(conn: sqlite3.Connection, user_id: int = 1) -> defaultdict[int, Done]:
    """What's done of each item; of one nothing is known of, nothing."""
    found = defaultdict(Done, {i: done_of(r) for i, r in progress_rows(conn, user_id).items()})
    for row in rows(conn, "SELECT item_id FROM timer WHERE user_id = ?", [user_id]):
        found[row["item_id"]] = dataclasses.replace(found[row["item_id"]], timing=True)
    return found


def fridays(item: Item) -> bool:
    """Whether how long it takes is Friday's to say, so what's done moves it. A length you typed is kept; what runs by
    itself takes what it takes, and so does "More on" (what's left of a project's own length)."""
    return (
        item.status == "todo"
        and item.when != "fixed"
        and item.amount == "fixed"
        and not item.background
        and item.duration_source in ("estimate", "preset")
        and bool(item.duration_units)
    )


def quarters(minutes: float) -> int:
    """To the nearest quarter hour."""
    return int(minutes / UNIT_MIN + 0.5) * UNIT_MIN


def guessed_range(item: Item) -> Range:
    """How long Friday said it takes, and how sure it was."""
    middle = float((item.duration_units or 0) * UNIT_MIN)
    low, high = (item.estimate_detail or {}).get("range") or (middle / UNSURE, middle * UNSURE)
    return Range(middle, min(low, middle / 1.1), max(high, middle * 1.1))  # never surer than a tenth each way


def left_exactly(item: Item, done: Done) -> Range:
    """What's left of a length of Friday's, to the minute, before what was only taken as done."""
    guess = guessed_range(item)
    if done.said is None:
        return still_to_do(guess, done.timed)
    share = done.said / guess.middle
    if done.said_at < done.said * MOST_TIMED:
        return still_to_do(guess, done.timed - done.said_at, share, 0)
    return still_to_do(guess, done.timed, share, done.said_at)


def in_quarters(left: float, done: Done) -> int:
    """What's left to the quarter hour. Past the guess it's never nothing while you work on it: not till you say so."""
    if done.said is not None and left <= 0:
        return 0
    left = max(left - done.assumed, 0.0)
    return max(quarters(left), UNIT_MIN if done.timed_last else 0)


def stand(item: Item, done: Done) -> Stand:
    """Where an item stands with this much of it done. With a length of Friday's, the time so far and how much you say
    is done move how long it takes in all (core/left.py); one you typed is kept, less what's done."""
    if not fridays(item):
        amount = item.duration_units if item.amount == "fixed" else None
        whole = amount * UNIT_MIN if amount is not None else None
        of = remaining_minutes(item, 0)
        share = min(done.minutes / of, 1.0) if done.said is not None and of else None
        return Stand(done.minutes, remaining_minutes(item, done.minutes), whole, share=share, timed=done.timed)
    guess = guessed_range(item)
    known = (item.estimate_detail or {}).get("range")
    if done.minutes == 0 and done.timed == 0:
        return Stand(0, int(guess.middle), int(guess.middle), *(known or (None, None)))
    exact = left_exactly(item, done)
    left = in_quarters(exact.middle, done)
    counted = done.said is None or done.said_at >= done.said * MOST_TIMED  # the time so far is all of the work so far
    so_far = (done.timed if counted else done.minutes - done.assumed) + done.assumed
    whole = max(quarters(so_far + left), UNIT_MIN)
    least = min(quarters(so_far + max(exact.low - done.assumed, 0)), whole) if known else None
    most = max(quarters(so_far + max(exact.high - done.assumed, 0)), whole) if known else None
    return Stand(so_far, left, whole, least, most, share_now(item, done, exact.middle), done.timed)


def share_now(item: Item, done: Done, left: float) -> float | None:
    """How much is done, from what you said then and what's left since: said half with 2 hours left, and an hour left
    now, it's three quarters."""
    if done.said is None:
        return None
    said = min(done.said / guessed_range(item).middle, 1.0)
    if said >= 1 or (done.timed == done.said_at and not done.assumed):
        return said
    then = left_exactly(item, dataclasses.replace(done, timed=done.said_at, assumed=0)).middle
    return min(max(1 - (1 - said) * max(left - done.assumed, 0) / then, said), 1.0)


def left_of(item: Item, done: Done) -> int | None:
    """What's left of an item, in minutes; None for open-ended work."""
    return stand(item, done).left


def left_after(item: Item, done: Done) -> list[float] | None:
    """What will be left of an item being timed after each further quarter hour of this sitting, the first as it began.
    A page or a phone that counts by itself between answers reads these: counting down to nothing, it said none was
    left past the guess while the plan said an hour. None: a length of yours, which does count down."""
    if not done.timing or not fridays(item):
        return None
    out = []
    for n in range(AHEAD + 1):
        then = done.worked(n * UNIT_MIN)
        left = max(left_exactly(item, then).middle - then.assumed, 0.0)
        out.append(round(max(left, 0.0 if then.said and left <= 0 else UNIT_MIN), 1))
    return out


def left_if(item: Item, done: Done, amount: int) -> list[int] | None:
    """What would be left if you said now that so much is done, for each twentieth of it: the details' progress bar
    shows it as you drag, before the answer. None: a length of yours."""
    if not fridays(item):
        return None
    return [left_of(item, done.says(round(n / 20 * amount))) or 0 for n in range(21)]


def actual_minutes(progress: list[dict[str, Any]], planned_minutes: int) -> tuple[int, str]:
    """Actual time for a completion (§8 rule 7): timer total, else review and retro, else the plan, assumed."""
    timer = sum(r["minutes"] for r in progress if r["source"] == "timer")
    if timer:
        return timer, "timer"
    reviewed = [r for r in progress if r["source"] in ("review", "retro")]
    if reviewed:
        source = "review" if any(r["source"] == "review" for r in reviewed) else "retro"
        return sum(r["minutes"] for r in reviewed), source
    return planned_minutes, "assumed"
