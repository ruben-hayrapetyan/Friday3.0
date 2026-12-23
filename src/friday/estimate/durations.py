"""How long a to-do takes when Friday decides, and how your own estimates run (DESIGN §6.6).

`guess_length` is the whole rule for Friday's lengths: change it here and every place that shows or plans one follows
(commands/estimates.py wires it). The bias check compares your typed estimates with actual times, per area.
"""

import math
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from statistics import median
from typing import Any

from friday.core.bias import bias_ratio  # noqa: F401  (estimates and the planner's cushion share it)
from friday.core.db import rows
from friday.core.settings import EstimateSettings
from friday.core.textnorm import plain_words
from friday.core.time import UNIT_MIN, format_utc
from friday.core.vacations import on_a_break

LEARNED_SOURCES = ("timer", "review", "retro")
KIND_WEIGHT = 2  # what a kind usually takes counts as much as this many like it


@dataclass(frozen=True)
class Guess:
    minutes: int  # in whole quarter hours
    # "method": similar (some like it), kind (none like it: what its kind takes you) or usual (too few of its kind
    # timed: the kind's own length); "like": how many like it; with some, "range_min", "used", each and its minutes, and
    # "kind_min", what its kind takes
    detail: dict[str, Any]


def history(
    conn: sqlite3.Connection,
    area: str | None,
    preset: str | None,
    now_utc: int,
    window_days: int,
    user_id: int = 1,
    settings: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Your finished work of this area (else kind) in the window, newest first; with `settings`, none from a break."""
    since = format_utc(now_utc - window_days * 1440)
    column, value = ("area", area) if area is not None else ("preset", preset)
    found = rows(
        conn,
        f"SELECT * FROM completions WHERE user_id = ? AND {column} IS ? AND completed_utc >= ? "
        f"AND actual_source IN ({', '.join('?' * len(LEARNED_SOURCES))}) ORDER BY completed_utc DESC",
        [user_id, value, since, *LEARNED_SOURCES],
    )
    if settings is None:
        return found
    on_break = on_a_break(conn, user_id, settings)  # a break's lengths say nothing of yours (core/vacations.py)
    return [r for r in found if not on_break(r["completed_utc"])]


def guess_length(
    title: str,
    area: str | None,
    preset: str | None,
    usual_min: int | None,
    past: list[dict[str, Any]],
    settings: EstimateSettings,
) -> Guess | None:
    """How long this takes when Friday decides (22 Dec): the `k` you timed most like it, by the words their titles
    share, its own tag's first and then the latest, pulled toward what its kind takes you (the middle of those timed,
    or the kind's `usual_min` until `min_samples` are). With none like it, what its kind takes. One best guess, the
    same with a deadline or without. `title` is type text; `past` is what you timed, newest first."""
    same_kind = [r["actual_minutes"] for r in past if r["preset"] == preset]
    kind_min = median(same_kind) if len(same_kind) >= settings.min_samples else usual_min
    alike = []
    for row in past:
        shared = shared_words(title, area, row["norm_title"], row["area"])
        if shared >= settings.min_similarity:
            alike.append((shared + (settings.area_bonus if area is not None and row["area"] == area else 0), row))
    # sorting is stable and `past` newest first: among those as like it, the latest
    best = [row for _, row in sorted(alike, key=lambda pair: -pair[0])[: settings.k]]
    if best:
        minutes = [row["actual_minutes"] for row in best]
        near = max(UNIT_MIN, median(minutes))
        toward = max(UNIT_MIN, kind_min) if kind_min else near
        # in log minutes, as lengths spread: twice as long is as far off as half as long
        log_min = (len(best) * math.log(near) + KIND_WEIGHT * math.log(toward)) / (len(best) + KIND_WEIGHT)
        used = [{"title": row["norm_title"], "minutes": row["actual_minutes"]} for row in best]
        detail = {"method": "similar", "like": len(best), "range_min": [min(minutes), max(minutes)], "used": used}
        if kind_min:
            detail["kind_min"] = round(kind_min)  # in the length too, so the details can say so
        return Guess(quarters(math.exp(log_min)), detail)
    if not kind_min:
        return None
    method = "kind" if len(same_kind) >= settings.min_samples else "usual"
    return Guess(quarters(kind_min), {"method": method, "like": 0})


def shared_words(title_a: str, area_a: str | None, title_b: str, area_b: str | None) -> float:
    """How much of the longer title the two share, their tags' words in and numbers out: "chem problem set 4" and
    "problem set 5" two of three. None when all they share is the tag: "essay" isn't like every "reading" of its
    course. Not `similarity`: that calls a title the same as any it's contained in, so "CS 5" was like all of CS."""
    a, b = ({w for w in title.split() if not w.isdecimal()} for title in (title_a, title_b))
    tags = area_words(area_a) | area_words(area_b)
    if a != b and not (a & b) - tags:
        return 0.0
    a, b = a | area_words(area_a), b | area_words(area_b)
    return len(a & b) / max(len(a), len(b)) if a and b else 0.0


def area_words(area: str | None) -> set[str]:
    """A tag's words, which a tagged to-do's title is kept without (`norm`): "problem set" in CHEM 2090 is like an
    untagged "Chem problem set"."""
    return set(plain_words(area)) if area else set()


def quarters(minutes: float) -> int:
    """Up to the next quarter hour (a hair over one is that one)."""
    return max(1, math.ceil(round(minutes / UNIT_MIN, 6))) * UNIT_MIN
