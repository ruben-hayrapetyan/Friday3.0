"""Friday's own length for a to-do, decided in one place (22 Dec, the user: "the 'friday decides' button doesn't
actually do anything", "even when it is predicting, its usually not correct"): adding with no length, the "Friday
decides" button (a length of null), the details' "Friday would say" and the Inbox's guess all ask `friday_guess`. The
rule itself is estimate/durations.py's `guess_length`. Kept apart from `learned.py`, so `add` can use it without the
review machinery."""

import sqlite3
from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from typing import Any

from friday.commands.fields import length_by
from friday.commands.registry import Ctx
from friday.commands.sizes import size_there, sizes_there
from friday.core.db import rows
from friday.core.items import Item, amount_units
from friday.core.textnorm import norm, type_text
from friday.core.time import UNIT_MIN, format_utc, parse_utc, planning_date
from friday.core.vacations import break_dates
from friday.estimate.durations import LEARNED_SOURCES, Guess, guess_length
from friday.estimate.size import size_from, size_of
from friday.planner.store import area_names, kv_get

ENERGY_DAYS = 56
# a to-do's length, whose it is and what it's from
LENGTHS = ("duration_units", "duration_source", "friday_estimate_units", "your_estimate_units", "estimate_detail")


def friday_guess(
    ctx: Ctx,
    title: str,
    area: str | None,
    preset: str | None,
    notes: str = "",
    there: Mapping[str, float] | None = None,
) -> Guess | None:
    """How long Friday says it takes: from the size its title or notes say, else its instructions (`there`, 24 Dec:
    commands/sizes.py), or the kind's usual length, moved by what you timed (not with "Adjust new estimates" switched
    off). None for a kind with no usual length, no size and nothing like it timed."""
    past: list[dict[str, Any]] = []
    if learns_lengths(ctx.conn, ctx.settings, ctx.user_id):
        past = timed_to_learn(ctx.conn, ctx.settings, ctx.now_utc, ctx.user_id)[0][::-1]
    if preset == "Exam prep":  # an exam's own words are about sitting it, not preparing for it
        there = None
    size = size_of(title, notes) or size_from(there or {})
    return guess_length(
        read_as(ctx, title, area), area, preset, usual_lengths(ctx), past, ctx.settings["estimate"], size
    )


def usual_lengths(ctx: Ctx) -> dict[str, int]:
    """Each kind's own length, in minutes."""
    return {
        name: kind.duration_units * UNIT_MIN for name, kind in ctx.settings["presets"].items() if kind.duration_units
    }


def read_as(ctx: Ctx, title: str, area: str | None) -> str:
    """A title as lengths are matched by it: its words without its tag's or any number."""
    return type_text(norm(title, ctx.settings["text"].rules(), area))


def as_guessed(guess: Guess) -> dict[str, Any]:
    """A to-do's length left to Friday: the guess, whose it is and where it came from; no estimate of yours."""
    units = guess.minutes // UNIT_MIN
    source = "preset" if guess.detail["method"] == "usual" else "estimate"
    return {"duration_units": units, "duration_source": source, "friday_estimate_units": units,
            "your_estimate_units": None, "estimate_detail": guess.detail}  # fmt: skip


def item_guess(ctx: Ctx, item: Item) -> Guess | None:
    """How long Friday would say a to-do takes now: what "Friday decides" would set. None for what has no one length
    (an event, a goal)."""
    if item.when == "fixed" or item.amount != "fixed":
        return None
    area = area_names(ctx.conn, ctx.user_id).get(item.area_id) if item.area_id else None
    there = size_there(ctx.conn, item.id)
    return friday_guess(ctx, item.title, area, item.preset, item.notes or "", there)


def fitted_chunk(ctx: Ctx, before: Item, after: Item) -> int:
    """The smallest piece after a new length: a 15-minute assignment is done in one go, as when it's added; made
    longer again, it's back to its kind's smallest piece rather than split into 15-minute bits."""
    kind = ctx.settings["presets"].get(after.preset) if after.preset else None
    usual = max(before.min_chunk_units, kind.min_chunk_units if kind and kind.min_chunk_units else 1)
    amount = amount_units(after)
    return min(usual, amount) if amount else usual


def whose_length(given: dict[str, Any]) -> dict[str, Any]:
    """What a repeating to-do keeps of whose its length is: yours, as you typed it, or Friday's to decide as each of
    its times is made (`decided`). (22 Dec, the review: it kept nothing, so your 45 minutes said "Friday's guess".)"""
    if given.get("duration_min") is None:
        return {"duration_source": "preset", "your_estimate_units": None}
    return {"duration_source": "you", "your_estimate_units": -(-given["duration_min"] // UNIT_MIN)}


def decided(ctx: Ctx, item: Item) -> Item:
    """One time of a repeating to-do as it's made: with Friday's length when it's Friday's to decide, from what you've
    timed by then."""
    if length_by(ctx, item) != "friday" or (guess := item_guess(ctx, item)) is None:
        return item
    out = replace(item, **as_guessed(guess))
    return replace(out, min_chunk_units=fitted_chunk(ctx, item, out))


def learns_lengths(conn: sqlite3.Connection, settings: dict[str, Any], user_id: int) -> bool:
    """Whether Friday's lengths come from what you timed: from the start, until you switch it off in Insights."""
    return settings["learn"].durations != "off" and kv_get(conn, "learned_durations_wanted", True, user_id) is not False


def in_use(settings: dict[str, Any], kept: dict[str, Any] | None, module: str) -> bool:
    """In auto mode, or once you approved it in suggest mode."""
    mode = getattr(settings["learn"], module)
    if not kept or mode == "off":
        return False
    return mode == "auto" or bool(kept.get("approved"))


def learning_starts(conn: sqlite3.Connection, settings: dict[str, Any], now_utc: int, user_id: int, module: str) -> int:
    """Where what a learner learns from starts: its window back from now, or when you last pressed Start over on it,
    whichever is later. So Start over means "learn from what I do from now on" (30 Nov: it was undone the next night,
    and on the test users' line a minute later, learned again from the same finished things)."""
    days = settings["estimate"].window_days if module == "durations" else ENERGY_DAYS + 1
    window = now_utc - days * 1440
    reset = kv_get(conn, f"learned_{module}_since", None, user_id)
    return max(window, parse_utc(reset) + 1) if reset else window  # that minute and all before it are forgotten


def timed_to_learn(conn: sqlite3.Connection, settings: dict[str, Any], now_utc: int, user_id: int) -> tuple[list, int]:
    """The timed finished work lengths are learned from, oldest first, and how much timed work is set aside: done on a
    break (any pace counts since 23 Nov: "Count every day"). Insights counts these too (22 Nov: a tester with 14 timed
    was told Friday needed a few more, the count reading every timed thing and the learner only these). Not what you
    answered "None of it" to: no minutes say nothing of how long it takes (22 Dec). Each with its to-do's title and
    notes, and the size its instructions say, which say how much of it there was (24 Dec)."""
    tz, day_start = settings["time"].timezone, settings["time"].grid_spec().day_start
    since = format_utc(learning_starts(conn, settings, now_utc, user_id, "durations"))  # Start over (30 Nov)
    timed = rows(
        conn,
        f"SELECT c.*, i.title, i.notes FROM completions c LEFT JOIN items i ON i.id = c.item_id "
        f"WHERE c.user_id = ? AND c.completed_utc >= ? AND c.actual_minutes > 0 "
        f"AND c.actual_source IN ({', '.join('?' * len(LEARNED_SOURCES))}) "
        f"ORDER BY c.completed_utc, c.id",
        [user_id, since, *LEARNED_SOURCES],
    )
    there = sizes_there(conn, user_id)
    timed = [r | {"size": there.get(r["item_id"])} for r in timed]
    if tz is None:
        return timed, 0
    on_break = break_dates(conn, user_id)

    def counts(day: date) -> bool:
        return day not in on_break

    found = [r for r in timed if counts(planning_date(parse_utc(r["completed_utc"]), tz, day_start))]
    return found, len(timed) - len(found)
