"""The work an assignment's instructions ask for, counted from their words on your computer, no AI asked (change 7,
24 Dec, the user: "Friday counts problems, pages, words and chapters itself. Nothing new is sent"); a to-do's title and
notes are counted by the same rules (size.py). The words around each number say whether it's work to do. Much isn't:
points, "3 pages max", "see page 12", a rubric's rows, what a quiz covers. Where that can't be told it counts nothing,
as a wrong size is worse than none.

The instructions themselves are never kept, logged or sent: only what `work_in` answers leaves here."""

import re
from html import unescape

from friday.core.html_text import html_text
from friday.estimate.mentions import (
    LEAST,
    MOST,
    NAME,
    POINTS,
    WRITE,
    Mention,
    Number,
    in_figures,
    in_sentences,
    last,
    mention,
    words,
)

MOST_HTML, MOST_TEXT = 1_000_000, 60_000  # characters of it read: more is a book pasted in

A_PAGE = re.compile(r"</[a-z][a-z0-9]*\s*>|<(?:p|li|br|hr|img)\b[^<>]{0,2000}>", re.IGNORECASE)  # not plain text

# ---- the words around a mention ----
WAIVED = (
    r"(?:optional|extra[\s-]credit|bonus|suggested|recommended|ungraded|not (?:be )?(?:graded|required|collected)"
    r"|for (?:extra )?practice|practice only|further reading|supplementa\w+|if you(?: would|['’]d)? (?:like|want))"
)
NOT_THESE = r"(?:do not|don['’]t|need not|skip|omit|ignore|except|instead of)"
WAIVED_FIRST = words(rf"\b(?:{WAIVED}|{NOT_THESE})\b[^.]*$")
WAIVED_AFTER = words(rf"^\W*(?:\w[\w'’]*+\W++){{0,4}}?{WAIVED}\b")
WAIVES_NEXT = words(rf"(?:{WAIVED}|{NOT_THESE})\b[^)]*$")
LIMIT_FIRST = words(
    r"\b(?:max|maximum|no (?:more|longer) than|(?:not|to) exceed|exceeds?|at most|up to|under"
    r"|(?<!no )(?<!not )(?:less|fewer) than|limit|limited|within|over|more than|longer than|shorter than|beyond)\b"
    r"(?: (?:of|to|is|the|a|about|length))*\W*$"
)
LIMIT_AFTER = words(
    r"^\W*(?:in length\W+)?(?:max|maximum|limit|or (?:less|fewer|under|shorter)|at (?:the )?most|tops)\b"
)
FOR_EVERY = words(r"^\W*(?:apiece|per|every|(?:a|an|each) (?:day|week|night|chapter|class|section))\b")
EACH = words(r"^\W*each\b|^[^.,;]{0,40}\bof each\b")
EACH_FIRST = words(r"\b(?:each|every|per)\b(?! of\b)[^.,;]*$")
ANOTHER_TIME = words(r"\b(?:revis(?:e|ing)|edit|proofread|review|comment on)\b|\bwill be\W*$")
GRADED = words(r"^\W*(?:will be|are|is|were|was|get) (?:\w+ )?(?:graded|checked|selected|chosen|dropped|picked)\b")
TO_ASK = words(r"^ each\b|^\W*(?:about|for (?:class|discussion|section|lecture)|to ask|you have|of your own)\b")
ASKING = words(r"\b(?:bring|write|post|ask|come|prepare)\b(?!.*\banswers?\b)")
LOOK_AT = words(
    r"\b(?:see(?: also)?|refer to|look (?:at|over)|like|similar to|unlike|hints?(?: (?:for|to|on))?|cf\.?"
    r"|(?<!submit )(?<!write )(?<!turn in )(?<!prepare )(?<!your )(?:solutions?|answers) (?:to|for)"
    r"|covers?|covering|regarding|concerning|than|help (?:with|on)|from previous)\W*(?:the )?$"
)
WHERE = words(r"\b(?:on|from|at|of|in|to|(?<!go )through|for|with|about)\W*(?:the )?$")
UP_TO = words(r"\b(?:through|to|until|till|past|after|before)\W*$")
NAMING = words(r"(?<!turn )(?<!hand )\b(?:for|in|on)\W*$")
IN_CLASS = words(r"\bwill be (?:discussed|reviewed|covered|solved|posted|worked)\b")
IS_ABOUT = words(r"\W*(?:are|is|will|can|may|use|ask|require)s?\b(?! (?:due|required|assigned|to be))")
HAS_POINTS = words(r"\W*\d+\s*(?:points?|pts)")
SPEAKS_OF = words(  # "Chapter 5 covers…", "the chapter 5 quiz"
    r"^\W*(?:quiz|homework|hw|work-?sheets?|problems?|exercises?|questions?|test|exam|review|notes|covers?|discuss(?:es)?"
    r"|describes?|explains?|contains?|introduces?|has|have"
    r"|packet|(?:reading|study) guide|assignment|lab|project|summary|outline|vocab\w*)\b"
)
STATES = r"has|have|contains?|consists? of|includes?|comprises|there are|there will be|total"
STATED = words(rf"\b(?:{STATES})\b")
DO = words(
    rf"\b(?:{STATES}|do|does|complete|solve|answers?|start|begin|work|works|attempt|finish|try|turn in|hand in|submit"
    r"|write up|respond to|address|choose|pick|select|with|of|prove|that['’]s)\b"
)
READ = words(r"\b(?:re-?)?read\b|\b(?:skim|finish)\b")
READING = words(r"\b(?:readings?|articles?|excerpts?|novel)\b")
THEIR_READING = words(  # "Chapter 4 reading", but not its reading quiz
    r"^\W*readings?\b(?!\W+(?:guide|quiz|questions?|notes?|responses?|checks?|logs?|journal|worksheet|comprehension))"
)
WRITING = words(
    r"\b(?:writ(?:e|es|ing|ten)|essays?|papers?|reports?|draft|memo|respon(?:se|d)s?|reflections?|proposals?"
    r"|summar(?:y|ize)|analysis|double[\s-]spaced|single[\s-]spaced|typed|handwritten|journal|abstract|statement|letter"
    r"|critique|biography|post|length|font|mla|apa|chicago style|page count|word count|manuscript|plan|story|prospectus"
    r"|narrative)\b"
)
NOT_READ = words(  # pages to fill in, copy or look on
    r"\b(?:work-?books?|work-?sheets?|note-?books?|photos?|scans?|upload|prints?|submit|turn in|hand in|complete"
    r"|exercises?|problems?|questions?|bring|attach|fill|on pages?|syllabus|memorize)\b"
)
OF_NOTES = words(r"\s*of (?:notes|code|data|graph|work)\b")
MAKING = words(r"\b(?:create|make|prepare|submit|build|design|give|turn in|presentation|present|deck|write|your)\b")
LEARNING = words(r"\b(?:vocab\w*|learn|memorize|define|spell\w*|new|key|sight)\b")
TIMED = words(
    r"\b(?:quiz(?:zes)?|exam|midterm|prelim|test|multiple[\s-]choice|true[\s/-]+false|time limit|timed|attempts?)\b"
    r"|\byou (?:will )?have \d+ (?:minutes|hours?)"
)
JOINED = words(r"^[\s,;&(]*(?:and|then|plus|also|as well as)?[\s,]*(?:the )?$")
APART = words(r"\bread\b|\b(?:and|then|plus|also)\W*(?:the )?$")
CHOSEN = words(r"\b(?:choose|pick|select|any)\b")
IN_ALL = words(r"\b(?:total|in all|altogether)\b")


def work_in(instructions: str, title: str = "", quiz: bool = False) -> dict[str, float]:
    """How much an assignment's instructions, a web page's part as Canvas has them or plain text, say there is to do:
    {"problems": 9, "pages": 14}; {} where they don't say. Struck-out text is no longer asked for, and a quiz's
    questions are answered there and then, in its own time, not worked on before it."""
    text = instructions[:MOST_HTML]
    text = html_text(text, struck_out=False) if A_PAGE.search(text) else unescape(text)
    found = work_said(text[:MOST_TEXT], title)
    return {unit: n for unit, n in found.items() if not (quiz and unit in ("problems", "proofs"))}


def work_said(text: str, title: str = "", own: bool = False) -> dict[str, float]:
    """How much of each thing a text says there is to do. `title`: what it's under, as an essay's "4 pages" are to
    write; `own`: the text is itself a title, where a few words are all there is ("8 problems", "p. 12")."""
    text = in_figures(text)
    found = [m for s in in_sentences(text) for m in mentions_in(s, title, own)]
    if TIMED.search(text):  # a quiz's questions are answered there and then
        found = [m for m in found if m.unit != "problems" or (m.numbers and not TIMED.search(m.before))]
    out = {unit: how_many(unit, [m for m in found if m.unit == unit]) for unit in MOST}
    asked = [m for m in found if m.unit == "problems" and m.told and not m.waived]
    if (out["words"] or out[WRITE]) and all(m.count and m.name.startswith("q") for m in asked):
        out["problems"] = 0  # the questions a paper answers aren't more work than it
    if out["words"] >= 150 * out[WRITE]:
        out[WRITE] = 0  # "1500 words (about 5 pages)" is one paper
    return {unit: n for unit, n in out.items() if n}


def mentions_in(sentence: str, title: str, own: bool) -> list[Mention]:
    found: list[Mention] = []
    at = 0
    for name in NAME.finditer(sentence):
        if name.start() >= at and (m := mention(sentence, name, at)):
            found.append(m)
            at = m.end
    for i, m in enumerate(found):
        prior, following = found[i - 1] if i else None, found[i + 1] if i + 1 < len(found) else None
        m.before = sentence[prior.end if prior else 0 : m.start][-200:]
        m.after = sentence[m.end : following.start if following else len(sentence)][:200]
        judge(m, prior, following is not None, title, own)
        if prior and (prior.unit, m.unit, m.told) == ("chapters", "pages", True) and not APART.search(m.before):
            prior.told = False  # "Chapter 7, pp. 201–238" is those pages
    return found


def judge(m: Mention, prior: Mention | None, more: bool, title: str, own: bool) -> None:
    """Whether a mention is work to do, by the words around it: before it, those nearest it when there's one before."""
    joined = prior if prior and JOINED.match(m.before) else None  # "problems 1–4 and questions 5–6": as the one before
    near = re.split(r"\)" if ")" in m.before else ",", m.before)[-1] if prior else m.before
    after = WAIVES_NEXT.sub("", m.after) if more else m.after
    m.waived = bool(
        WAIVED_FIRST.search(near) or WAIVED_AFTER.search(after)
        or (joined and joined.waived and WAIVED_FIRST.search(joined.before))
    )  # fmt: skip
    if m.waived:
        return
    if not m.count:
        judge_list(m, joined, near, title, own)
    elif LIMIT_FIRST.search(near) or LIMIT_AFTER.search(m.after) or FOR_EVERY.search(m.after) or GRADED.search(m.after):
        m.told = near.rstrip().lower().endswith("all") and not LIMIT_AFTER.search(m.after)  # "all 8 will be graded"
    else:
        judge_count(m, joined, near, title, own)


def judge_count(m: Mention, joined: Mention | None, near: str, title: str, own: bool) -> None:
    if m.unit == "problems":
        bare = len(near.split()) <= 4 and not re.match(r"\W*(?:was|were|is|are|can|will|may)\b", m.after, re.I)
        told = bare or bool(DO.search(near)) or bool(joined and joined.told)
        m.told = told and (own or m.count > 1) and not TO_ASK.search(m.after) and not ASKING.search(near)
    elif m.unit == "proofs":
        m.told = True
    elif m.unit == "chapters":
        m.told = own or bool(READ.search(near) or READING.search(near) or (joined and joined.read))
    elif m.unit == "slides":  # to look through; ones to make take far longer, how long can't be told
        m.told = not MAKING.search(near) and not MAKING.search(m.after[:40])
    elif EACH.search(m.after) or EACH_FIRST.search(near) or ANOTHER_TIME.search(near):
        return
    elif m.unit == "words":
        a_list = LEARNING.search(near[-40:]) or re.match(r"\s*(?:bank|list|search)\b", m.after, re.I)
        m.told = not a_list and place_of(READ, near) <= place_of(WRITING, near)
    elif not OF_NOTES.match(m.after):
        judge_pages(m, near, title, own)


def place_of(pattern: re.Pattern[str], text: str) -> int:
    """Where the last of its words is, before every place with none."""
    found = last(pattern, text)
    return found.start() if found else -1


def judge_pages(m: Mention, near: str, title: str, own: bool) -> None:
    """Pages counted are read or written, as the words nearest say; as neither, they could be anything."""
    reads, writes = place_of(READ, near), place_of(WRITING, near)
    if reads <= writes and (writes >= 0 or WRITING.search(m.after[:80])):
        m.told, m.unit = True, WRITE
    elif reads >= 0 or READING.search(near) or READING.search(m.after[:40]):
        m.told = m.read = True
    elif WRITING.search(title):
        m.told, m.unit = True, WRITE
    else:
        m.told = own


def judge_list(m: Mention, joined: Mention | None, near: str, title: str, own: bool) -> None:
    alone, ends = len(m.numbers) == 1, not re.search(r"\w", m.after)
    whole = own and ends and not m.before.strip()
    if LOOK_AT.search(near) or IN_CLASS.search(m.after):
        return
    if m.unit in ("problems", "proofs"):
        told = bool(DO.search(near)) or bool(joined and joined.told and joined.unit == m.unit)
        only_named = IS_ABOUT.match(m.after) or NAMING.search(near) or (alone and HAS_POINTS.match(m.after))
        m.told = not only_named and (told or whole or not alone)
        m.named = not m.told and not re.search(r"[a-z]", POINTS.sub("", m.before), re.I)
        return
    reads = bool(READ.search(near) or READING.search(near) or (joined and joined.read))
    if (m.unit != "pages" and SPEAKS_OF.search(m.after)) or (WHERE.search(near) and not (m.unit == "pages" and reads)):
        return
    if m.unit == "chapters":
        listed = ends and not re.search(r"[a-z]", m.before, re.I)  # "Ch. 4–6", under "Week 3 reading"
        readings = own and bool(THEIR_READING.match(m.after))
        m.told = reads or readings or (own and ends and not alone) or (listed and bool(READING.search(title)))
    elif m.unit == "slides":
        m.told = not alone and not MAKING.search(near)
    elif not (alone and UP_TO.search(near)):  # "read to page 60": from where?
        m.told = reads or whole or not (alone or NOT_READ.search(near) or NOT_READ.search(m.after[:60]))
    m.read = m.told


# ---- how many in all ----


def how_many(unit: str, said: list[Mention]) -> float:
    """All the text says of one thing, each once: "do problems 1–8 … submit problems 1–8" is eight."""
    told = [m for m in said if m.told and not m.waived]
    lists, counts = [m.numbers for m in told if m.numbers], [m for m in told if m.count]
    waived = {n for m in said if m.waived for n in m.numbers}
    if unit == "pages":  # two texts' pages have the same numbers
        listed = sum(len(pages - waived) for pages in {frozenset(numbers) for numbers in lists})
    else:
        listed = len(without(set().union(*lists), waived))
    n = in_all(counts)
    if n and unit == "problems" and not listed:  # "6 problems. Problem 4 is extra credit."
        n = max(n - len({x[1:] for x in waived if x[1] <= n}), 0)
    if listed and n:  # "there are 8 questions: … questions 1–8 …"
        n = max(listed, n) if all(STATED.search(m.before) or m.count <= listed for m in counts) else listed + n
    total = n or listed or (all_named(said, waived) if unit == "problems" else 0)
    return total if LEAST.get(unit, 0) <= total <= MOST[unit] else 0


def in_all(counts: list[Mention]) -> float:
    if whole := [m.count for m in counts if IN_ALL.search(m.after[:30]) or IN_ALL.search(m.before[-30:])]:
        return whole[0]
    if chosen := [m.count for m in counts if CHOSEN.search(m.before)]:  # "6 problems. Choose any 4."
        return sum(chosen)
    each = list(dict.fromkeys(m.count for m in counts))
    return max(each) if each and 2 * max(each) == sum(each) else sum(each)  # "10 questions: 6 short and 4 long"


def all_named(said: list[Mention], waived: set[Number]) -> int:
    """How many there are where each has only its own heading: "Problem 1 (10 points) … Problem 2 …"."""
    named = [m.numbers for m in said if m.named]
    numbers = {n for _, n, _ in without(set().union(*named), waived)}
    return len(numbers) if len(named) > 1 and len(numbers) > 1 and numbers == set(range(1, len(numbers) + 1)) else 0


def without(numbers: set[Number], waived: set[Number]) -> set[Number]:
    """Less those waived, and those said again with no section: "submit problems 1–8" after "5.1: problems 1–8"."""
    in_sections = {x[1:] for x in numbers if x[0]}
    off = {x[1:] for x in waived if not x[0]}
    return {x for x in numbers if (x[0] or x[1:] not in in_sections) and x not in waived and x[1:] not in off}
