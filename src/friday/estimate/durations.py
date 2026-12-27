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

import numpy as np

from friday.core.bias import bias_ratio  # noqa: F401  (estimates and the planner's cushion share it)
from friday.core.db import rows
from friday.core.settings import EstimateSettings
from friday.core.textnorm import plain_words
from friday.core.time import UNIT_MIN, format_utc
from friday.core.vacations import on_a_break
from friday.estimate.lengths import LATEST, Range, Work, predict, replay
from friday.estimate.size import Size, size_from, size_of

LEARNED_SOURCES = ("timer", "review", "retro")


@dataclass(frozen=True)
class Guess:
    minutes: int  # in whole quarter hours
    # "range": [least, most], where it falls two times in three; "method": similar (some like it), size (its words say
    # how much there is), kind (what its kind takes you) or usual (too few of its kind timed: the kind's own length);
    # "like": how many like it, with "range_min", "used", each and its minutes, and "kind_min", what its kind takes;
    # "size": {"problems": 8}, with "over", how the ones like it ran against what theirs would take (1.33: a third
    # over; none when some ran over and some under), or with none like it "timed", how many of anything you timed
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
    usual: Mapping[str, int],
    past: list[dict[str, Any]],
    settings: EstimateSettings,
    size: Size | None = None,
) -> Guess | None:
    """How long this takes when Friday decides, and the range it takes two times in three (24 Dec, change 7;
    lengths.py): it starts from the size its words give, else its kind's `usual` length, and what you timed moves it,
    each as much as it's like this one. The same with a deadline or without. `title` is type text; `past` is what you
    timed, newest first, each with its to-do's own title and notes, which say its size, or else its instructions'."""
    same_kind = [r["actual_minutes"] for r in past if r["preset"] == preset]
    best = most_like(title, area, past, settings)

    def starts(kind: str | None, sized: Size | None) -> float:
        """Its size's minutes, its kind's usual ones, else what that kind took you."""
        own = [r["actual_minutes"] for r in past if r["preset"] == kind] or [r["actual_minutes"] for r in best]
        return max(1.0, (sized and sized.minutes) or usual.get(kind or "") or median(own or [0]))

    if not (size or usual.get(preset or "") or same_kind or best):
        return None
    timed = []
    for row in past[::-1]:
        its = size_timed(row)
        work = Work(row["preset"], row["area"], row["norm_title"], starts(row["preset"], its), its is not None)
        timed.append((work, max(1.0, row["actual_minutes"])))
    found = predict(Work(preset, area, title, starts(preset, size), size is not None), timed, like_words)
    detail: dict[str, Any] = {"method": "usual", "like": len(best)}
    if best:
        minutes = [row["actual_minutes"] for row in best]
        used = [{"title": row["norm_title"], "minutes": row["actual_minutes"]} for row in best]
        detail |= {"method": "similar", "range_min": [min(minutes), max(minutes)], "used": used}
    elif size:
        detail["method"] = "size"
    elif len(same_kind) >= settings.min_samples:
        detail["method"] = "kind"
    if size:
        detail["size"] = dict(size.parts)
        ran = [row["actual_minutes"] / starts(row["preset"], size_timed(row)) for row in best]
        if ran and (min(ran) >= 1 or max(ran) <= 1):
            detail["over"] = round(math.exp(sum(map(math.log, ran)) / len(ran)), 2)
        elif past and not best:
            detail["timed"] = min(len(past), LATEST)
    elif best and (
        kind_min := median(same_kind) if len(same_kind) >= settings.min_samples else usual.get(preset or "")
    ):
        detail["kind_min"] = round(kind_min)  # in the length too, so the details can say so
    middle, detail["range"] = in_quarters(found)
    return Guess(middle, detail)


def size_timed(row: Mapping[str, Any]) -> Size | None:
    """How much work a finished to-do was: from its own title and notes, else its instructions' (commands/sizes.py)."""
    return size_of(row.get("title") or "", row.get("notes") or "") or size_from(row.get("size") or {})


def most_like(title: str, area: str | None, past: list[dict[str, Any]], settings: EstimateSettings) -> list[dict]:
    """The few most like it of what you timed (`past`, newest first)."""
    alike = []
    for row in past:
        shared = shared_words(title, area, row["norm_title"], row["area"])
        if shared >= settings.min_similarity:
            alike.append((shared + (settings.area_bonus if area is not None and row["area"] == area else 0), row))
    # sorting is stable and `past` newest first: among those as like it, the latest
    return [row for _, row in sorted(alike, key=lambda pair: -pair[0])[: settings.k]]


def in_quarters(found: Range) -> tuple[int, list[int]]:
    """A length and its range as Friday says them, in whole quarter hours."""
    middle = quarters(found.middle)
    return middle, [min(middle, max(1, int(found.low // UNIT_MIN)) * UNIT_MIN), max(middle, quarters(found.high))]


def guessed_in_turn(
    timed: list[dict[str, Any]], usual: Mapping[str, int], settings: EstimateSettings
) -> list[tuple[int, list[int]] | None]:
    """What `guess_length` would have said of each of these finished to-dos (oldest first) from only the ones before
    it: a length and its range, or None where it would have had nothing to go on. The same rule, worked out all at
    once (`lengths.replay`): 200 of them one by one take minutes."""
    n = len(timed)
    starts, unknown, works = np.ones((n, n)), set(), []
    for j, row in enumerate(timed):
        size = size_timed(row)
        fixed = (size and size.minutes) or usual.get(row["preset"] or "")
        works.append((Work(row["preset"], row["area"], row["norm_title"], 1.0, size is not None),
                      max(1.0, row["actual_minutes"])))  # fmt: skip
        if fixed:
            starts[j, :] = max(1.0, fixed)
            continue
        # a kind with no usual length starts from what you'd timed of it by then, else from the ones most like it
        own = [r["actual_minutes"] for r in timed[:j] if r["preset"] == row["preset"]] or [
            r["actual_minutes"] for r in most_like(row["norm_title"], row["area"], timed[:j][::-1], settings)
        ]
        if own:
            starts[j, j] = max(1.0, median(own))
        else:
            unknown.add(j)
        for i in range(j + 1, n):
            starts[j, i] = max(1.0, median(r["actual_minutes"] for r in timed[:i] if r["preset"] == row["preset"]))
    return [None if i in unknown else in_quarters(found) for i, found in enumerate(replay(works, like_words, starts))]


def like_words(a: Work, b: Work) -> float:
    return shared_words(a.words, a.course, b.words, b.course)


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
