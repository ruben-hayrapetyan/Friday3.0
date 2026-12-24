"""Whether two titles name the same thing (27 Oct: "please scan for duplicates before proposing things to me. I have
gotten many requests to add duplicates"), for the inbox to set aside what you already have.

Read as words (abbreviations spelled out, "seven" and "VII" as 7, letters apart from digits), two titles are the same
thing when
- their courses don't differ: "CHEM 2090" and "CHEM 2091" are two courses; a title without one may be either;
- their numbers are the same: "PS 9" isn't "PS 10", and "Quiz" isn't "Quiz 3"; a code like "A4" counts as one;
- their lettered parts don't differ: "Part A" isn't "Part B"; "Write-Up 'B'" is "Write-Up B";
- and their words are one inside the other ("Core Values Impact" in "Core Values Impact (Required)"), or mostly the
  same ("AI Module Proof of Completion", "AI Literacy Proof of Completion"), once an initialism in one is spelled out
  by the other's words ("WWA" for "Weekly Writing Assignment", "dd" for "Design Doc").

Rooms ("(room 155)") and other numbers of three digits or more are where, not which: they must agree when both have
one, but a title with one may be the same as one without. A word before one may be a course Friday doesn't know ("CSC
110"): held against a course of three digits it does know, or another word before the same number, it's another one.
Pure: words only, no database."""

import re
from dataclasses import dataclass
from functools import lru_cache

from friday.core.textnorm import TextRules, expand_abbreviations, normalize_numbers, plain_words

# Words that never tell two things apart, beyond your stopwords.
FILLER = frozenset("a an the of for on to and in at with my your by due".split())
COURSE_SUBJECT = re.compile(r"^[a-z]{2,6}$")
COURSE_NUMBER = re.compile(r"^\d{4}$")
# Many schools number courses with three digits, as rooms are ("Olin 245"): a course when the word before is a subject,
# or when it's a code in brackets, all capitals ("[ZOOL 205]"), as a school's site writes it (23 Dec, the audit: "101"
# was read as a room two courses' "Weekly Discussion Post 3" shared, and the second was set aside unasked).
SHORT_NUMBER = re.compile(r"^\d{3}$")
SUBJECTS = frozenset(
    "acct anth arab arth asl astr bio biol biology chem chemistry chin cis coms comm cs csci econ economics educ engl "
    "engr eng english fren french geog geol germ gov govt hist history hlth honr ital japn jour kin latn ling math "
    "mech mgmt mktg mus musi nurs nutr phil philosophy phys physics pols poli posc psci psy psyc psych psychology "
    "relg reli russ soc soci sociol sociology span spanish sped stat stats statistics thea univ wgs wgst writ".split()
)
CODE_IN_BRACKETS = re.compile(r"[\[(]\s*([A-Z]{2,6})[\s-]?(\d{3})\s*[\])]")
COUNTED = frozenset("page pages pg pp no number step steps read do".split())  # "page 120", "do 100": never a course
WHERE_WORDS = frozenset({"room", "rm", "hall", "building", "floor", "fl", "flr", "level"})
ORDINAL = frozenset({"st", "nd", "rd", "th"})  # "3rd", split by plain_words into "3" and "rd"
# Words that say which course or what to do, not which thing: two readings for CS ("CS read Sorting", "CS read
# Recursive sorting algorithm") share them and are still two (27 Oct, your to-dos). They don't count towards a match.
PLAIN = frozenset(
    "read reading do finish work study studying review cs chem chemistry math psych psychology econ economics bio "
    "biology phys physics engrg engl english hist history orie ece mae cee info".split()
)


@dataclass(frozen=True)
class Reading:
    courses: frozenset[str]  # "chem 2090"
    numbers: frozenset[str]  # which one: "9", "a4" (one or two digits, or a letter and digits)
    places: frozenset[str]  # numbers of three digits or more that aren't a course: rooms
    letters: frozenset[str]  # lettered parts: "b" in "Part B"
    words: tuple[str, ...]  # the rest, in order, plurals made singular
    maybe: frozenset[str] = frozenset()  # "csc 110", "olin 245": a course, or a room; its number is in `places`


QUOTED_LETTER = re.compile(r"""(?<![A-Za-z])['"‘’“”]([A-Za-z])['"‘’“”](?![A-Za-z])""")


@lru_cache(maxsize=20_000)
def read_title(title: str, rules: TextRules) -> Reading:
    """What a title says, remembered: each new to-do is compared with every one you have (23 Dec: a list of 1,000
    took 25 s to bring in, nearly all of it reading the same titles again)."""
    raw = normalize_numbers(expand_abbreviations(plain_words(title), rules.abbreviations), rules.numbered_words)
    quoted = {m.lower() for m in QUOTED_LETTER.findall(title)}
    codes = {(m[1].lower(), m[2]) for m in CODE_IN_BRACKETS.finditer(title)}
    stop = FILLER | rules.stopwords
    courses: set[str] = set()
    numbers: set[str] = set()
    places: set[str] = set()
    letters: set[str] = set()
    words: list[str] = []
    maybe: set[str] = set()
    i = 0
    while i < len(raw):
        w, nxt = raw[i], raw[i + 1] if i + 1 < len(raw) else None
        prev = raw[i - 1] if i else None
        coded = nxt is not None and (COURSE_NUMBER.match(nxt) or (SHORT_NUMBER.match(nxt)
                                     and (w in SUBJECTS or (w, nxt) in codes)))  # fmt: skip
        if coded and COURSE_SUBJECT.match(w) and w not in rules.numbered_words:
            courses.add(f"{w} {nxt}")
            i += 2
            continue
        a_place = w in rules.numbered_words or w in WHERE_WORDS or w in COUNTED or w in stop
        if nxt is not None and SHORT_NUMBER.match(nxt) and COURSE_SUBJECT.match(w) and not a_place:
            maybe.add(f"{w} {nxt}")  # read as before besides: a room, until it's held against a course
        if len(w) == 1 and w.isalpha() and nxt is not None and nxt.isdecimal() and len(nxt) <= 2:
            numbers.add(f"{w}{nxt}")  # "A4", "Q3": a letter and its number, split by plain_words
            i += 2
            continue
        if w.isdecimal() and nxt in ORDINAL and i + 2 < len(raw) and raw[i + 2] in WHERE_WORDS:
            # "(3rd floor, Appel)": where it is, not which one (29 Oct: the same table tennis practice from two
            # calendars, one saying its floor, was asked about every week)
            places.add(f"{w} {raw[i + 2]}")
            i += 3
            continue
        if w.isdecimal():
            (numbers if len(w) <= 2 and prev not in WHERE_WORDS else places).add(w)  # "Room 12" is a place
        elif len(w) == 1 and w.isalpha():
            # A lone letter is a part ("Part B", "Write-Up 'B'"), but "a" and "i" only when quoted, after a word like
            # "part", or last: elsewhere they're an article or a pronoun ("a dentist appointment").
            article = w in ("a", "i") and w not in quoted and (prev is None or prev not in rules.numbered_words)
            if not (article and nxt is not None):
                letters.add(w)
        elif w not in stop and w not in WHERE_WORDS:
            words.append(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
        i += 1
    return Reading(
        frozenset(courses), frozenset(numbers), frozenset(places), frozenset(letters), tuple(words), frozenset(maybe)
    )


def spelled_out(words: tuple[str, ...], other: tuple[str, ...]) -> list[str]:
    """`words` with each initialism the other spells out replaced by its words: "wwa" by "weekly writing assignment"."""
    out: list[str] = []
    for w in words:
        found = None
        if 2 <= len(w) <= 6 and w.isalpha() and w not in other:
            for start in range(len(other) - len(w) + 1):
                run = other[start : start + len(w)]
                if "".join(x[0] for x in run) == w:
                    found = list(run)
                    break
        out.extend(found or [w])
    return out


def same_thing(a: str, b: str, rules: TextRules) -> bool:
    """Whether titles `a` and `b` name the same thing (see above)."""
    return same_reading(read_title(a, rules), read_title(b, rules))


def same_reading(x: Reading, y: Reading) -> bool:
    if x.courses and y.courses and not (x.courses & y.courses):
        return False
    if other_course(x, y):
        return False
    if x.numbers != y.numbers:
        return False
    if x.places and y.places and not (x.places & y.places):
        return False
    if x.letters and y.letters and x.letters != y.letters:
        return False
    xs, ys = set(spelled_out(x.words, y.words)), set(spelled_out(y.words, x.words))
    if xs == ys and (xs or x.numbers or x.courses):
        return True  # the same words: "Read" and "read", "CS 2112 A4" and "A4 [CS 2112]"
    if not xs or not ys:
        return False
    # Words like "CS" and "read" still tell two things apart ("Chapter 4 reading", "Chapter 4 quiz"), but don't
    # count as what makes two the same.
    shorter, longer = sorted((xs, ys), key=len)
    if shorter <= longer:
        # One inside the other is the same with enough to go on: two telling words, a number, the course or the room.
        told = len(shorter - PLAIN) >= 2
        return told or bool(x.numbers) or bool(x.courses & y.courses) or bool(x.places & y.places)
    shared = xs & ys
    return len(shared - PLAIN) >= 2 and len(shared) / len(xs | ys) >= 0.6


def other_course(x: Reading, y: Reading) -> bool:
    """Whether one's course, of three digits, isn't what the other says before such a number (24 Dec, the audit: with
    MATH among the subjects Friday knows and CSC not, "CSC 110 Homework 3" was "MATH 120 Homework 3" again), or both say
    another word before the same number. A course of four digits is no room's number: "Chem Lecture (Baker 200)" may be
    CHEM 2090's."""
    codes = [{c for c in r.courses if len(c.split()[1]) == 3} | r.maybe for r in (x, y)]
    if not codes[0] or not codes[1] or codes[0] & codes[1]:
        return False
    if (x.courses and not y.courses and codes[0] - x.maybe) or (y.courses and not x.courses and codes[1] - y.maybe):
        return True
    numbers = [{c.split()[1] for c in r.maybe} for r in (x, y)]
    return bool(numbers[0] & numbers[1])


def numbered(reading: Reading) -> bool:
    """Whether it says which one it is ("PS 9", "A4"): then the same one with another date is that one moved."""
    return bool(reading.numbers)
