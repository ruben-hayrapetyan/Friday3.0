"""What a text counts, found in its words (change 7, 24 Dec): each name with its numbers ("problems 1–8 and 12",
"pp. 188–201") or number with its name ("8 problems", "a 5-page essay") is a mention. Whether it's work to do is
instructions.py's to say."""

import re
from dataclasses import dataclass, field

WRITE = "pages to write"
# The most a sane assignment has of each, in the order they're said, and the fewest worth counting
MOST = {"proofs": 30, "problems": 150, "chapters": 12, "pages": 400, WRITE: 60, "words": 30_000, "slides": 400}
LEAST = {"words": 50}
SPELLED = "zero one two three four five six seven eight nine ten eleven twelve".split()

MOST_LISTED = 60  # numbers in one list

Number = tuple[str, int, str]  # section, number, letter: "3.9b" is ("3", 9, "b")


def words(pattern: str) -> re.Pattern[str]:
    """A pattern in any capitals. The text it reads has single spaces (`in_figures`)."""
    return re.compile(pattern, re.IGNORECASE)


# ---- what's counted, and its numbers ----
NAME = words(
    r"(?<![a-z_])(?:(?P<proofs>proofs?)|(?P<problems>problems?|probs?|exercises?|exs?|questions?|qs?|#)"
    r"|(?P<chapters>chapters?|chaps?|chs?)|(?P<pages>pages?|pgs?|pp?)|(?P<words>words?)(?!\s+problems?)"
    r"|(?P<slides>slides?))(?![a-z_])"
)
SHORT = words(r"#|probs?|exs?|qs?|chaps?|chs?|pgs?|pp?")  # only before its numbers: "5 p" is an hour
ONE = r"(?:#|q|no\.)?\s*(\d{1,5})(?:\.(\d{1,3}))?(?:([a-h])(?![a-z])|\(([a-h])\))?"
TO = r"\s*(?:-|–|—|‒|to\b|through\b|thru\b)\s*"
PARTS = r"\s*\(\s*[a-h](?:\s*(?:,|-|–|and|&)\s*[a-h])+\s*\)"  # "2.5(a, b)" is one problem
ELEMENT = words(rf"\s*{ONE}(?:{TO}{ONE}|{PARTS})?")
KINDS = (  # a word or two between a number and pages, chapters, words or slides
    r"(?:practice|short|long|review|textbook|reading|written|essay|typed|handwritten|full|assigned|different|separate"
    r"|double[\s-]spaced|single[\s-]spaced|journal|formal)"
)
# After a number of a list: it's a number of something else ("problems 1–8, 20 points"; "3-5 pm"; "10/12")
OTHER = words(
    r"\s*(?:%|/\s*\d|:\d|\.\d|[ap]\.?m\b|(?:st|nd|rd|th)\b|[\s-]*(?:points?|pts?|percent|minutes?|mins?|hours?|hrs?"
    r"|days?|weeks?|times?|sentences?|paragraphs?|sources?|students?|people|parts?|examples?|attempts?)\b"
    rf"|[\s-]*(?:{KINDS}[\s-]+){{0,2}}(?:problems?|exercises?|questions?|chapters?|pages?|words?|slides?|proofs?)\b"
    r"(?!\.?\s*#?\d))"
)
COMMA = words(r"\s*(?:,\s*(?:and\b|&)?|;|&|\+|and\b)")
LEAD = words(r"\.?\s*(?:numbers?|nos?\.|from|:)?\s*")
ODD = words(r"\s*,?\s*\(?\s*(odd|even)s?(?:[\s-]*(?:only|numbered|numbers|ones))?\b\)?")
ODD_FIRST = words(r"\b(odd|even)(?:[\s-]*number(?:ed|s))?\s*$")
# "1–30 every third", "1a–c", "1, 3, 5, …, 19"
UNSURE = words(r"\W*(?:every|multiples|eo[oe])\b|\s*[-–]\s*[a-z]\b|[\s,]*(?:\.{3}|…)")
LEFT_OUT = words(
    r"\W*(?:(?:do|and) )?(?:except|excluding|but not|omit|omitting|skip|skipping|not|without)\b(?: for)?\s*(?:the )?"
    r"(?:problems?|exercises?|questions?|pages?|pp?\.?|#|numbers?)?"
)
FIGURE = rf"(?<![\w./:$<≤-])(\d{{1,5}}(?:\.\d)?)(?:{TO}(\d{{1,5}}(?:\.\d)?))?[\s-]*"
COUNT = words(rf"{FIGURE}(?:{KINDS}[\s-]+){{0,2}}$")
COUNT_PROBLEMS = words(  # any word or two: "4 thermodynamics problems", but not "20 points: problem"
    rf"{FIGURE}(?:(?!(?:of|the|a|an|and|or|in|on|to|for|from|per|with|by|is|are|due|points?|pts?|minutes?|hours?|days?"
    r"|weeks?|students?|people|pages?|words|sentences?|paragraphs?|sources?|if|you|your|at|am|pm)\b)"
    r"[a-z][a-z'’]*[\s-]+){0,2}$"
)
PICKED = words(r"(?<![\w.-])(\d{1,2}) (?:out )?of (?:the )?$")  # "any 3 of problems 1–5"
PICKED_OF = words(  # "2 of the following 5 questions"
    r"\b(\d{1,3}) (?:out )?of (?:(?:the|these|those|your|any) (?:following )?(?:\d{1,3} )?|\d{1,3} )"
    r"(?=(?:[a-z-]+ ){0,2}(?:problems|questions|exercises|proofs|chapters)\b)"
)
ITS_OWN = words(  # the number is another thing's name: "Homework 5 problems", "Oct 12 questions"
    r"(?:homework|hw|assignment|lab|set|week|unit|module|lecture|lesson|part|section|sec\.|§|quiz|exam|test|day|chapter"
    r"|ch\.|project|discussion|problem|question|exercise|no\.|#|year|grade|level|version|group|class|session"
    r"|(?:jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]*\.?)\s*#?\s*$"
)
PLACE = r"(?:section|sec\.|§§?|chapter|ch\.|unit|part)\s*(\d+(?:\.\d+)?|[A-Z]\b)"
PLACE_AFTER = words(rf"\W*(?:from|of|in|at the end of)?\s*(?:the )?{PLACE}")
PLACE_FIRST = words(PLACE)
POINTS = words(r"\b(?:points?|pts?)\b|\d\s*%")
SHORTENED = set(
    "p pp pg pgs ch chs chap ex exs no nos prob probs sec vol ed eds dr prof mr mrs ms fig eq st al vs".split()
)


@dataclass
class Mention:
    unit: str
    name: str
    start: int
    end: int
    numbers: set[Number] = field(default_factory=set)  # the numbers listed
    count: float = 0  # or how many it says there are
    before: str = ""  # its sentence's words since the mention before it
    after: str = ""  # and up to the next
    told: bool = False  # it's work to do
    named: bool = False  # it only names them, as "Problem 1 (10 points)" does
    waived: bool = False  # optional, extra credit, not to do
    read: bool = False


# ---- the text as sentences ----


def in_figures(text: str) -> str:
    """The text with its numbers in figures, and without links' addresses or the names of sets ("Problem set 8")."""

    def put(pattern: str, by: str, text: str) -> str:
        return words(pattern).sub(by, text)

    text = re.sub(r"[\u00a0\u2009\u202f \t]+", " ", text)
    text = put(r"(?<!\S)(?=\S*(?:https?://|www\.|@))\S+", " ", text)
    text = put(r"\b(\d{1,3}),(\d{3})\b(?=[\s-]*(?:(?:-|–|—|to)\s*[\d,]+[\s-]*)?words?\b)", r"\1\2", text)
    text = put(r"\bproblem sets?\b|\bp-?sets?\b|\bwords? of\b|\bquestion sets?\b", " ", text)
    for n, word in enumerate(SPELLED):
        text = put(rf"\b{word}\b", str(n), text)
    text = put(r"\bbetween (\d+) and (\d+)\b", r"\1-\2", text)
    text = put(
        r"\bword count\s*(?:of|is|:|(?:must|should) be)?\s*(\d+(?:\s*(?:-|–|to)\s*\d+)?)\b", r"count \1 words", text
    )
    return PICKED_OF.sub(r"\1 ", text)


def in_sentences(text: str) -> list[str]:
    """Its sentences, each cell of a table its own; a rubric's rows, which are about points, left out."""
    out = []
    for line in text.split("\n"):
        if " | " in line and POINTS.search(line):
            continue
        for cell in line.split(" | "):
            at = 0
            for stop in re.finditer(r"(?<![.;!?])[.;!?]+(?=[\s)”\"]|$)", cell):
                if not goes_on(cell, stop):
                    out.append(cell[at : stop.end()])
                    at = stop.end()
            out.append(cell[at:])
    return out


def goes_on(line: str, stop: re.Match[str]) -> bool:
    """A stop that ends no sentence: "pp. 40", "approx. ten", "1–4; 6; 8"."""
    before = re.split(r"[^\w.]", line[max(0, stop.start() - 12) : stop.start()])[-1]
    after = line[stop.end() : stop.end() + 12].lstrip(' )”"(“')[:1]
    return (stop[0] == "." and (before.lower() in SHORTENED or after.islower())) or (stop[0] == ";" and after.isdigit())


# ---- the mentions in a sentence ----


def mention(sentence: str, name: re.Match[str], since: int) -> Mention | None:
    """What a name's numbers say, those listed after it or the one before it; None where it has none."""
    unit, before = name.lastgroup or "", sentence[max(since, name.start() - 60) : name.start()]
    count = None if SHORT.fullmatch(name[0]) else (COUNT_PROBLEMS if unit in ("problems", "proofs") else COUNT)
    n = count.search(before) if count else None
    there_are = counted(sentence, name, unit, n) if n else None
    colon = sentence[name.end() : name.end() + 2].lstrip().startswith(":")
    listed = None if unit == "words" else numbers_but(sentence, name.end(), unit, before)
    if listed and not (there_are and colon):  # "12 problems: 4 from each section"
        numbers, end = listed
        if name[0] == "#" and len(numbers) < 2:
            return None  # "#1" names one
        some = PICKED.search(before)
        if some and int(some[1]) < len(numbers):
            return Mention(unit, name[0].lower(), name.start(), end, count=int(some[1]))
        return Mention(unit, name[0].lower(), name.start(), end, numbers=numbers)
    return there_are


def counted(sentence: str, name: re.Match[str], unit: str, n: re.Match[str]) -> Mention | None:
    start = name.start() - len(n[0])
    ends = [float(x) for x in n.groups() if x]
    if ITS_OWN.search(sentence[max(0, start - 24) : start]):
        if len(ends) == 1 or not re.search(r"\d\s+[-–—]\s+\d", n[0]):
            return None
        ends = ends[1:]  # "Homework 4 - 10 problems"
    if ends[-1] > MOST[unit] or (unit not in ("pages", "words") and any(x % 1 for x in ends)):
        return None
    out = Mention(unit, name[0].lower(), start, name.end(), count=sum(ends) / len(ends))  # "5–7 pages" is six
    odd = ODD.match(n[0][n.end(2) - n.start() :]) if len(ends) == 2 else None
    if unit == "problems" and len(ends) == 2 and (odd or ends[0] == 1):  # "1–15 odd problems"
        out.count, out.numbers = 0, spread([("", int(ends[0]), int(ends[1]), "", odd[1].lower() if odd else "")])
    return out


def numbers_but(sentence: str, at: int, unit: str, before: str) -> tuple[set[Number], int] | None:
    """The numbers listed from here, less those left out: "1–31 odd, except 17"."""
    listed = numbers_after(sentence, at, unit, before)
    less = LEFT_OUT.match(sentence, listed[1]) if listed else None
    off = numbers_after(sentence, less.end(), unit) if less else None
    if listed is None or off is None:
        return listed
    here = {n[1:] for n in off[0]}
    return {n for n in listed[0] if n[1:] not in here}, off[1]


Span = tuple[str, int, int, str, str]  # section, first, last, letter, and "odd" or "even"


def numbers_after(sentence: str, at: int, unit: str, before: str = "") -> tuple[set[Number], int] | None:
    """The numbers listed from here, "1–8, 12 and 15", and where they end; None with none, or none sure."""
    lead, odd_first = LEAD.match(sentence, at), ODD_FIRST.search(before)
    end = at = lead.end() if lead else at
    spans: list[Span] = []
    while (m := ELEMENT.match(sentence, at)) and not OTHER.match(sentence, m.end()):
        span = one_span(m, unit)
        if span is None or UNSURE.match(sentence, m.end()):
            return None
        odd = ODD.match(sentence, m.end())
        end = odd.end() if odd else m.end()
        spans.append((*span, (odd or odd_first)[1].lower() if odd or odd_first else ""))  # type: ignore[index]
        comma = COMMA.match(sentence, end)
        if not comma or len(spans) > MOST_LISTED:
            break
        at = comma.end()
    if not spans or len(spans) > MOST_LISTED or (spans[-1][0] and re.match(r"\s*:\s*\d", sentence[end : end + 6])):
        return None  # "problems 4.2: 1, 3" are a section's
    ranges = [s for s in spans if s[2] > s[1]]
    if unit != "pages" and len(ranges) > 1 and len({s[1] for s in ranges}) == 1:  # "3-12, 3-15": chapter 3's 12 and 15
        spans = [(str(s[1]), s[2], s[2], "", "") if s in ranges else s for s in spans]
    numbers = spread(spans)
    place = PLACE_AFTER.match(sentence, end) or last(PLACE_FIRST, sentence[max(0, at - 200) : at])
    if unit != "pages" and place:
        numbers = {(section or place[1], n, letter) for section, n, letter in numbers}
    return numbers, end


def one_span(m: re.Match[str], unit: str) -> tuple[str, int, int, str] | None:
    """(section, first, last, letter) of "3.1–3.9", "12" or "2a"; None for one that makes no sense."""
    a, sub, letter, in_brackets, b, sub_b, *_ = m.groups()
    section, first = (a, int(sub)) if sub else ("", int(a))
    if b is None:
        return section, first, first, (letter or in_brackets or "").lower()
    if sub_b and b != a:
        return None
    until = int(sub_b or b)
    if until < first and unit == "pages" and len(b) < len(a):
        until = int(a[: -len(b)] + b)  # "pp. 188-92"
    return (section, first, until, "") if first <= until <= first + 2 * MOST[unit] else None


def spread(spans: list[Span]) -> set[Number]:
    return {
        (section, n, letter)
        for section, first, until, letter, odd in spans
        for n in range(first, until + 1)
        if not odd or first == until or n % 2 == (odd == "odd")
    }


def last(pattern: re.Pattern[str], text: str) -> re.Match[str] | None:
    return max(pattern.finditer(text), key=lambda m: m.start(), default=None)


def place_of(pattern: re.Pattern[str], text: str) -> int:
    found = last(pattern, text)
    return found.start() if found else -1
