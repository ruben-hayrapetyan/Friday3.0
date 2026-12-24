"""How much work an assignment says it is, read from its own words on your computer, no AI asked (change 7, 24 Dec):
"problems 1-8, 12", "pp. 40-72", "1500 words", "a 5-page paper", "ch. 4 and 5", and from it, the minutes most people
would need. Only where to start from: what you've timed moves it (lengths.py)."""

import re
from dataclasses import dataclass
from functools import lru_cache

NUMBER = r"\d{1,5}(?:\.\d{1,3})?[a-z]?"
SPAN = rf"{NUMBER}(?:\s*(?:-|–|—|to|through|thru)\s*{NUMBER})?"
LIST = rf"{SPAN}(?:\s*(?:,|;|&|and)\s*(?:and\s+)?(?:#\s*)?{SPAN})*"
SPELLED = "zero one two three four five six seven eight nine ten eleven twelve".split()

# What's counted, its names before or after the number, minutes for each, and the most a sane assignment has of it
UNITS: dict[str, tuple[str, float, int]] = {
    "proofs": (r"proofs?", 35, 30),
    "problems": (r"problems?|probs?|exercises?|exs?|questions?|qs?", 15, 150),
    "chapters": (r"chapters?|chs?|chaps?", 60, 12),
    "pages": (r"pages?|pgs?|pp?", 3, 400),
    "words": (r"words?", 0.18, 30_000),
    "slides": (r"slides?", 1.5, 400),
}
WRITING = re.compile(r"\b(?:essay|paper|write|writing|draft|report|response|memo|reflection|proposal)\b", re.I)
WRITE_PAGE_MIN = 45  # a page to write, not to read


@dataclass(frozen=True)
class Size:
    parts: tuple[tuple[str, float], ...]  # ("problems", 8), ("pages", 12)
    minutes: float


@lru_cache(maxsize=4096)
def size_of(title: str, notes: str = "") -> Size | None:
    """What a to-do's title, else its notes, says it holds; None when neither counts anything."""
    for text in (title, notes[:4000]):
        found = counted(text)
        if found:
            writing = bool(WRITING.search(title))
            total = sum(n * minutes_each(unit, writing) for unit, n in found.items())
            return Size(tuple(found.items()), total)
    return None


def minutes_each(unit: str, writing: bool) -> float:
    return WRITE_PAGE_MIN if unit == "pages" and writing else UNITS[unit][1]


def counted(text: str) -> dict[str, float]:
    """How many of each thing the text counts. "Problem set 8" and "Chapter 4 quiz" name one, and count nothing."""
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)  # 1,500
    text = re.sub(r"\bproblem sets?\b|\bp-?sets?\b|\bwords? of\b", " ", text, flags=re.I)
    for n, word in enumerate(SPELLED):
        text = re.sub(rf"\b{word}\b", str(n), text, flags=re.I)
    out: dict[str, float] = {}
    for unit, (names, _, most) in UNITS.items():
        after = re.search(rf"(?<![\w.-])({NUMBER}(?:\s*(?:-|–|to)\s*{NUMBER})?)[\s-]*(?:{names})\b", text, re.I)
        before = re.search(rf"\b(?:{names})\.?\s*#?\s*({LIST})", text, re.I)
        n = how_many(before[1]) if before and unit != "words" else (most_of(after[1]) if after else 0)
        named = unit == "chapters" and n == 1 and not re.search(r"\bread", text, re.I)
        if 0 < n <= most and not named:
            out[unit] = n
    return out


def value(said: str) -> float:
    found = re.match(r"\d+(?:\.\d+)?", said.strip())
    return float(found[0]) if found else 0.0


def most_of(said: str) -> float:
    """ "5-7 pages" to write is six of them."""
    ends = [value(x) for x in re.findall(NUMBER, said)]
    return sum(ends) / len(ends) if ends else 0


def how_many(said: str) -> float:
    """ "1-8, 12" is nine; "3.1-3.9" too: their last numbers are what counts."""
    total = 0
    for part in re.split(r",|;|&|\band\b", said):
        ends = [int(re.findall(r"\d+", x)[-1]) for x in re.findall(NUMBER, part)]
        if len(ends) == 2 and ends[1] >= ends[0]:
            total += ends[1] - ends[0] + 1
        elif ends:
            total += len(ends) if len(ends) == 1 else 1
    return total
