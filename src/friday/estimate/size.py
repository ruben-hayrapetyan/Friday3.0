"""How much work a to-do is, and the minutes most people would need for it (change 7, 24 Dec): from what its title or
notes count ("problems 1-8, 12", "pp. 40-72", "1500 words", "a 5-page paper"), else what its instructions in Canvas
do. Read on your computer, no AI asked (instructions.py). Only where to start from: what you've timed moves it
(lengths.py)."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache

from friday.estimate.instructions import work_said
from friday.estimate.mentions import WRITE

# Minutes for each of what's counted
EACH_MIN = {"proofs": 35, "problems": 15, "chapters": 60, "pages": 3, WRITE: 45, "words": 0.18, "slides": 1.5}
WRITING = re.compile(r"\b(?:essay|paper|write|writing|draft|report|response|memo|reflection|proposal)\b", re.I)


@dataclass(frozen=True)
class Size:
    parts: tuple[tuple[str, float], ...]  # ("problems", 8), ("pages", 12)
    minutes: float


@lru_cache(maxsize=4096)
def size_of(title: str, notes: str = "") -> Size | None:
    """What a to-do's title, else its notes, says it holds; None when neither counts anything."""
    if found := counted(title):
        return size_from(found, bool(WRITING.search(title)))
    return size_from(work_said(notes[:4000], title))


def size_from(found: Mapping[str, float], writing: bool = False) -> Size | None:
    """The size of so many of each thing, the pages of a `writing` title being to write."""
    parts = {unit: n for unit, n in found.items() if unit in EACH_MIN}
    minutes = sum(n * EACH_MIN[WRITE if unit == "pages" and writing else unit] for unit, n in parts.items())
    return Size(tuple(parts.items()), minutes) if parts else None


def counted(title: str) -> dict[str, float]:
    """How many of each thing a title counts, the few words it is. "Problem set 8" and "Chapter 4 quiz" name one, and
    count nothing. "A 5-page paper" is five pages: the title itself says they're to write."""
    found = work_said(title, own=True)
    if to_write := found.pop(WRITE, 0):
        found["pages"] = found.get("pages", 0) + to_write
    return found
