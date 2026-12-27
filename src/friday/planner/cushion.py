"""The learned cushion: your length is planned exactly, until the work you've timed of the same tag
(or kind, without one) shows you consistently run over. Then the plan reserves that much more for your estimate, up
to `estimate.cushion_cap` times it, and the to-do's details say so. Running under never shortens it: the length you see
is the length that's planned (22 Dec; a kind planned at a share of its length, 2 Nov, said so nowhere). Settings →
Advanced switches it off."""

import math
import sqlite3
from dataclasses import replace
from typing import Any

from friday.core.bias import bias_ratio
from friday.core.db import rows
from friday.core.items import Item
from friday.core.time import format_utc
from friday.core.vacations import on_a_break

LEARNED_SOURCES = ("timer", "review", "retro")
PICKED = "picked"  # in `estimate_detail`: the length, in units, you picked from Friday's range


def cushion(conn: sqlite3.Connection, area: str | None, preset: str | None, now_utc: int, settings: dict[str, Any],
            user_id: int, memo: dict[tuple[str | None, str | None], float]) -> float:  # fmt: skip
    """The factor your estimates for this tag or kind are planned at: 1, or how far over you consistently run."""
    key = (area, preset)
    if key not in memo:
        estimate = settings["estimate"]
        ratio = None
        if estimate.cushion:
            since = format_utc(now_utc - estimate.window_days * 1440)
            column, value = ("area", area) if area is not None else ("preset", preset)
            past = rows(
                conn,
                f"SELECT * FROM completions WHERE user_id = ? AND {column} IS ? AND completed_utc >= ? "
                f"AND actual_source IN ({', '.join('?' * len(LEARNED_SOURCES))}) ORDER BY completed_utc DESC",
                [user_id, value, since, *LEARNED_SOURCES],
            )
            on_break = on_a_break(conn, user_id, settings)  # break days run as they like (core/vacations.py)
            ratio = bias_ratio([r for r in past if not on_break(r["completed_utc"])], estimate)
        memo[key] = min(ratio, estimate.cushion_cap) if ratio is not None and ratio > 1 else 1.0
    return memo[key]


def your_guess(item: Item) -> bool:
    """Whether its length is a guess of yours, which the cushion is for. Not one you picked from Friday's own range
    (commands/length_question.py): that's from what your work took, and with the cushion on it "About 4h 15m", the
    longest there, was planned as 6h (25 Dec)."""
    if item.when == "fixed" or item.duration_source != "you":
        return False
    picked = (item.estimate_detail or {}).get(PICKED)
    return picked is None or picked != item.your_estimate_units


def cushioned(item: Item, factor: float) -> Item:
    """The item as planned: your estimate times the cushion, when you gave one and it runs over."""
    if factor <= 1 or item.amount != "fixed" or not your_guess(item) or not item.your_estimate_units:
        return item
    return replace(item, duration_units=max(item.duration_units or 0, math.ceil(item.your_estimate_units * factor)))
