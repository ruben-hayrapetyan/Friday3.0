"""Which of Chroma's paints each tag and each kind of work wears, as the Mac's pages decide it (web/src/theme/
LookProvider.tsx: `hueOf`, `kindPaints`): for the iPhone app, which draws with the same paints (C145; 11 Dec, the user:
"why is it the case that in the app the oclors are not preserved from the actual friday to the app"). The same answers
for the same tags and settings: tests/phone/paints.json holds a case both this and the web's test check.

A paint is a pigment's id ("green", web/src/lib/pigments.ts), a hue (an older tag's), or "n", the neutral gray."""

import re
from collections.abc import Iterable, Mapping
from math import atan2, cbrt, degrees, floor

PIGMENTS = ("red", "orange", "yellow", "sapgreen", "green", "blue", "purple", "violet", "pink", "graphite", "manganese")
# The order tags are dealt paints: each far from the one before. Vermilion is left out: red is kept for now and overdue.
AUTO_PAINTS = ("blue", "orange", "green", "violet", "yellow", "pink", "sapgreen", "purple", "graphite")
SCHOOLWORK = ("Assignment", "Reading", "Exam prep", "Project")
KIND_PAINT: dict[str, str] = {
    **dict.fromkeys(SCHOOLWORK, "green"),
    "Routine": "yellow",
    "Errand": "manganese",
    "Task": "manganese",
    "Work task": "blue",
    "Side project": "violet",
    "Habit": "purple",
    "Maybe": "graphite",
}
# Where a kind goes when an event category or calendar wears its paint, nearest the look first; the kinds that give way.
SPARE_PAINTS = ("violet", "graphite", "purple", "pink", "orange", "blue", "sapgreen")
MOVABLE = ("Side project", "Habit", "Maybe", "Work task")

Paint = str | int


def kind_paints(taken: Iterable[str]) -> dict[str, str]:
    """Each kind's paint, moved off paints your events wear (`taken`: their categories' and calendars' pigments) where
    a spare one is left. Two kinds never share one they were moved to."""
    taken = set(taken)
    paints = dict(KIND_PAINT)
    used = {p for kind, p in paints.items() if kind not in MOVABLE}
    for kind in MOVABLE:
        free = lambda p: p not in taken and p not in used  # noqa: E731
        own = paints[kind]
        paints[kind] = own if free(own) else next((p for p in SPARE_PAINTS if free(p)), own)
        used.add(paints[kind])
    return paints


def tag_paint(color: str | None, index: int) -> Paint:
    """A tag's paint: a pigment it was given, a hue (a number, or "n" for gray), an old hex color's hue, or, for one
    with none (every tag is dealt one when it's made, `next_paint`), one of Chroma's by its place among them (`index`,
    in the areas query)."""
    if color == "n":
        return "n"
    if color in PIGMENTS:
        return color
    if color and re.fullmatch(r"[0-9]{1,3}", color):
        return int(color) % 360
    if color and re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        return hex_hue(color)
    return AUTO_PAINTS[index % len(AUTO_PAINTS)]


def hex_hue(hex_color: str) -> int:
    """The OKLCH hue of a hex color."""

    def linear(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4  # pragma: no mutate (no channel is 0.04045)

    r, g, b = (linear(int(hex_color[i : i + 2], 16) / 255) for i in (1, 3, 5))  # pragma: no mutate (a 256th: same hue)
    lum = cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m = cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s = cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    a = 1.9779984951 * lum - 2.428592205 * m + 0.4505937099 * s
    bb = 0.0259040371 * lum + 0.7827717662 * m - 0.808675766 * s
    return floor(degrees(atan2(bb, a)) % 360 + 0.5)  # as JavaScript's Math.round: a half rounds up


def tag_paints(areas: Iterable[tuple[str, str | None]]) -> dict[str, Paint]:
    """Every tag's paint, by name, `areas` in the areas query's order (its index deals the unpainted ones)."""
    return {name: tag_paint(color, i) for i, (name, color) in enumerate(areas)}


def next_paint(areas: Iterable[tuple[str, str | None]]) -> str:
    """The paint a new tag is dealt, to keep: the first your tags wear least (23 Dec, the audit: a tag with none of its
    own wore one by its place in the alphabet, so a new tag changed the others' colors)."""
    worn = list(tag_paints(areas).values())
    return min(AUTO_PAINTS, key=worn.count)


def taken_paints(categories: Iterable[str | None], calendar_colors: Mapping[str, str]) -> set[str]:
    """The pigments your events wear: by their categories, and by a calendar's chosen color."""
    return {p for p in [*categories, *calendar_colors.values()] if p}
