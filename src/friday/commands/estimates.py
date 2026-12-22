"""Friday's own length for a to-do, decided in one place (22 Dec, the user: "the 'friday decides' button doesn't
actually do anything", "even when it is predicting, its usually not correct"): adding with no length, the "Friday
decides" button (a length of null), the details' "Friday would say" and the Inbox's guess all ask `friday_guess`. The
rule itself is estimate/durations.py's `guess_length`. Kept apart from `learned.py`, so `add` can use it without the
review machinery."""

import sqlite3
from datetime import date
from typing import Any

from friday.commands.registry import Ctx
from friday.core.db import rows
from friday.core.textnorm import norm, type_text
from friday.core.time import UNIT_MIN, format_utc, parse_utc, planning_date
from friday.core.vacations import break_dates
from friday.estimate.durations import LEARNED_SOURCES, Guess, guess_length
from friday.planner.store import kv_get

ENERGY_DAYS = 56


def friday_guess(ctx: Ctx, title: str, area: str | None, preset: str | None) -> Guess | None:
    """How long Friday says it takes: from what you timed, or the kind's usual length with nothing to go on or with
    "Adjust new estimates" switched off. None for a kind with no usual length and nothing like it timed."""
    kind = ctx.settings["presets"].get(preset or "")
    usual = kind.duration_units * UNIT_MIN if kind is not None and kind.duration_units else None
    past: list[dict[str, Any]] = []
    if learns_lengths(ctx.conn, ctx.settings, ctx.user_id):
        past = timed_to_learn(ctx.conn, ctx.settings, ctx.now_utc, ctx.user_id)[0][::-1]
    return guess_length(read_as(ctx, title, area), area, preset, usual, past, ctx.settings["estimate"])


def read_as(ctx: Ctx, title: str, area: str | None) -> str:
    """A title as lengths are matched by it: its words without its tag's or any number."""
    return type_text(norm(title, ctx.settings["text"].rules(), area))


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
    answered "None of it" to: no minutes say nothing of how long it takes (22 Dec)."""
    tz, day_start = settings["time"].timezone, settings["time"].grid_spec().day_start
    since = format_utc(learning_starts(conn, settings, now_utc, user_id, "durations"))  # Start over (30 Nov)
    timed = rows(
        conn,
        f"SELECT * FROM completions WHERE user_id = ? AND completed_utc >= ? AND actual_minutes > 0 "
        f"AND actual_source IN ({', '.join('?' * len(LEARNED_SOURCES))}) "
        f"ORDER BY completed_utc, id",
        [user_id, since, *LEARNED_SOURCES],
    )
    if tz is None:
        return timed, 0
    on_break = break_dates(conn, user_id)

    def counts(day: date) -> bool:
        return day not in on_break

    found = [r for r in timed if counts(planning_date(parse_utc(r["completed_utc"]), tz, day_start))]
    return found, len(timed) - len(found)
