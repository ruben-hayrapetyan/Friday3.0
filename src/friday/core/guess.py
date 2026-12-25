"""A task's kind and course read from its title when you didn't say, as personal's adapter read them:
"MATH 2940 HW 7" is an Assignment for MATH 2940, "Study guide for prelim 2" is Exam prep. Only presets you have are
guessed, and only when the title says so plainly; the add box shows the guess as a chip you can change. Pure.
"""

import re
from collections import Counter
from collections.abc import Container, Iterable

from friday.core.dates import MONTH_NAMES, TIME_WORDS, TOMORROW, WEEKDAY_NAMES
from friday.core.textnorm import plain_words

COURSE = re.compile(r"\b([A-Z]{2,5})\s?(\d{4})\b")
# Study guides, review sheets and practice exams are exam prep (personal's decision 45), ahead of everything else.
STUDY = re.compile(
    r"\b(study guide|review sheet|review packet|practice (exam|prelim|midterm|test|quiz|final)|cram|"
    r"prep (quiz|exam|prelim|midterm)|study for)\b",
    re.IGNORECASE,
)
# "Prep for" is exam prep for an exam or a course, and else a plain to-do: a camping trip's prep was exam prep, so
# never planned once its due had passed (the audit, 23 Dec).
PREP_FOR = re.compile(r"\bprep(are)? for\b", re.IGNORECASE)
EXAM_OR_COURSE = re.compile(
    r"\b(exam|prelim|midterm|final|quiz|test)(s|zes)?\b|\b[a-z]{2,5}\s?(?!20[2-4]\d)\d{4}\b", re.IGNORECASE
)
# One exercise is a workout unless it has a number that isn't a length ("Exercise 3.2", not "exercise 30 min").
EXERCISE = (
    r"exercises|exercise\s*#?\s*\d+(\.\d+)*(?![\d:.]|\s*(m|min|mins|minutes?|h|hrs?|hours?|am|pm|x|times?|days?)\b)"
)
PROBLEM_SET = re.compile(
    rf"\b(prob\w*\s*sets?|p-?sets?|hw\s*\d*|homework|ps\s*\d+|worksheets?|{EXERCISE})\b", re.IGNORECASE
)
# An all-day calendar entry that reads like something due rather than a day (15 Nov: "Strip, unless it says due"):
# homework and problem sets as a title says them, or an assignment. An exam or quiz is read as one, with its prep.
HANDED_IN = re.compile(rf"{PROBLEM_SET.pattern}|\bassignments?\b", re.IGNORECASE)
WORDS = (  # the first that matches wins
    ("Project", re.compile(r"\bproject\b", re.IGNORECASE)),
    (
        "Assignment",
        re.compile(
            r"\b(essay|draft|write[- ]?up|paper(?! (towels?|plates?|cups?|bags?|clips?|napkins?|routes?|trail|work))"
            r"|lab(?! (results?|coats?|goggles|tech|work|tests?)))\b",
            re.IGNORECASE,
        ),
    ),
    ("Reading", re.compile(r"\b(?:read|readings?|chapters?)\b|\bch\.", re.IGNORECASE)),
)
# Something to buy or fetch is an errand, whatever it's called: "buy paper", "pick up lab results" (the audit, 23 Dec).
# "Get through chapter 5" and "get feedback on essay" fetch nothing (24 Dec, the audit: they lost the kind they name).
FETCHED = re.compile(
    r"^\s*(buy|order|grab|pick up|get(?! (through|ahead|into|going|help|caught up)\b)"
    r"(?!.*\b(done|finished|started|graded|back to|feedback)\b))\b",
    re.IGNORECASE,
)


# An exam or quiz a title names. A title about it is its prep; one that names it in front of other work is that work,
# for the exam (9 Dec, the user: "Quiz corrections", done after the quiz, was read as the quiz's prep and so never
# planned after its due; "Midterm paper" was too). In English what a thing is comes last: "quiz corrections" are
# corrections. So what follows the exam's name decides: nothing, its prep, a time or a little word between, and the
# title is about the exam ("Quiz 3", "Midterm review", "Quiz on Friday", "Prelim 2 tomorrow"); another word, and it's
# other work. Its number, a second name and a course code are part of the name ("Midterm exam II", "Quiz CS 2110").
EXAM_NAME = re.compile(r"\b(prelim|midterm|exam|final exam|quiz)\b", re.IGNORECASE)
PREP = frozenset({"prep", "preparation", "review", "reviewing", "study", "studying", "practice", "cram", "cramming"})
WHEN = frozenset({*WEEKDAY_NAMES, *TOMORROW, *TIME_WORDS, *MONTH_NAMES, "today", "tonight", "morning", "afternoon",
                  "evening", "night", "week", "weekend", "next", "this"})  # fmt: skip
BETWEEN = frozenset({"for", "on", "in", "at", "by", "due", "before", "after", "about", "of", "from", "to", "the", "a",
                     "an", "and", "or", "with", "is"})  # fmt: skip
NAMED = re.compile(r"\b[a-z]{2,5}\s?\d{4}\b|\S*\d\S*|\b[ivx]{1,4}\b", re.IGNORECASE)  # a course code, a number


def about_an_exam(title: str) -> bool:
    """Whether a title is about the exam or quiz it names (its prep), not other work for it."""
    found = EXAM_NAME.search(title)
    if found is None:
        return False
    rest = NAMED.sub(" ", EXAM_NAME.sub(" ", title[found.end() :]))
    after = re.search(r"[^\W\d_]+|[^\w\s]", rest.lower())
    return after is None or not after[0].isalpha() or after[0] in PREP | WHEN | BETWEEN  # punctuation ends the name


def guess_preset(title: str, presets: Container[str]) -> str | None:
    """The preset a title says it is, if you have it."""
    if STUDY.search(title) or (PREP_FOR.search(title) and EXAM_OR_COURSE.search(title)):
        found = "Exam prep"
    elif PROBLEM_SET.search(title):
        found = "Assignment"
    elif about_an_exam(title):
        found = "Exam prep"
    elif FETCHED.search(title):
        found = None
    else:
        found = next((preset for preset, words in WORDS if words.search(title)), None)
        if found is None and EXAM_NAME.search(title):
            found = "Assignment"  # other work for an exam or quiz is schoolwork: "Quiz corrections"
    return found if found is not None and found in presets else None


def kind_there(kind: str, presets: Container[str]) -> str:
    """A kind Friday means to give, or the nearest you have once you've deleted it (the audit, 23 Dec: with Errand
    deleted no undated to-do could be added). Assignment can't be deleted: calendars and mail are read into it."""
    near = NEAREST.get(kind, ("Task", "Errand", "Chore"))
    return next((k for k in (kind, *near, "Assignment") if k in presets), kind)


# Work done over many sittings isn't a Task, which is one; what isn't here is.
NEAREST = {"Side project": ("Goal", "Project"), "Goal": ("Side project", "Project"), "Project": ("Work task",),
           "Work task": ("Assignment",), "Routine": ("Habit", "Chore", "Errand", "Task")}  # fmt: skip


def fallback_kind(title: str, dated: bool, presets: Container[str], school: bool = True,
                  year: int | None = None, tags: Iterable[str] = ()) -> str:  # fmt: skip
    """A to-do's kind when its title names none Friday knows (C97): schoolwork only when it says so (a course code,
    for a student), else a plain Task when it's dated, an Errand when not. Kinds you deleted fall back as before."""
    if school and dated and course_of(title, year, tags) and "Assignment" in presets:
        return "Assignment"
    if dated and "Task" in presets:
        return "Task"
    return "Assignment" if dated and "Assignment" in presets else kind_there("Errand", presets)


def course_of(title: str, year: int | None = None, tags: Iterable[str] = ()) -> str | None:
    """A course code in the title, like "CS 2110". From last year to three ahead of `year`, the number is a year ("File
    FAFSA 2027"; the audit, 23 Dec: it became a tag) unless you have that course as a tag."""
    m = COURSE.search(title)
    if m is None:
        return None
    code = f"{m.group(1)} {m.group(2)}"
    if year is not None and year - 1 <= int(m.group(2)) <= year + 3:
        wanted = plain_words(code)
        return code if any("".join(plain_words(t)) == "".join(wanted) for t in tags) else None
    return code


NUMBERED = re.compile(r"([A-Z]{2,})\s?\d{1,4}")  # a tag that is a name in capitals and a number, nothing else
# In capitals by anyone, whatever it's about: "US visa form" isn't the US 1010 tag's, nor is "call IT".
EVERYDAY = frozenset(
    "US UK EU TV PC ID IT HR PR AI AC PO OK AM PM TA OH PS HW CV VR DIY PDF FAQ USB GPS ATM ASAP".split()
)


def tag_in(title: str, tags: Iterable[str]) -> str | None:
    """The tag a title names by its name alone: "CHEM problems 1-8" with a CHEM 2090 tag (25 Dec, the user: "yes but
    again, classes might not be the only thing this is used for so be careful with this"). Only a tag that is a name in
    capitals and a number, a course or not; written as it is there; the only tag that starts so, and the only one the
    title names. Nothing else is read from it: that it's schoolwork, say."""
    names = {w for w in re.findall(r"[A-Za-z0-9]+", title) if w.isupper() and w.isalpha()} - EVERYDAY
    if title.isupper() and len(title.split()) > 1:  # a line all in capitals says nothing by them
        return None
    tags = list(tags)
    named = [t for t in tags if (m := NUMBERED.fullmatch(t.strip())) and m.group(1) in names]
    if len(named) != 1:
        return None
    name = named[0].strip().rstrip("0123456789 ").lower()
    others = [t for t in tags if t != named[0] and re.match(rf"{name}(?![a-z])", t.strip().lower())]
    return None if others or COURSE.search(title) else named[0]


EXAM = re.compile(r"\b(exam|prelim|midterm|final|quiz)\b", re.IGNORECASE)


def course_code(title: str) -> str | None:
    """A title's course with its number ("phys 2213" for "PHYS 2213 prelim 2 prep"), or None without one."""
    m = re.search(r"\b([A-Za-z]{2,5})\s?(\d{4})\b", title)
    return f"{m.group(1).lower()} {m.group(2)}" if m else None


def same_course(a: str, b: str) -> bool:
    """Two titles about the same course: by number when both give one (PHYS 1112's quiz isn't PHYS 2213's), else by
    the department or first word ("Math quiz prep" goes with "MATH 2940 Quiz 3")."""
    code_a, code_b = course_code(a), course_code(b)
    if code_a and code_b:
        return code_a == code_b
    return course_word(a) == course_word(b)


def course_word(title: str) -> str:
    """The course a title is about, as one word for comparing ("math" for "MATH 2940 Prelim"); its first word when
    no course code is found."""
    m = COURSE.search(title) or re.search(r"\b([A-Za-z]{2,5})\s?(\d{4})\b", title)
    return (m.group(1) if m else (title.split() or [""])[0]).lower()


# Words a to-do can start with that say what you'll do, not what it's for ("Read Papers for CUAI", "Email Linwei").
DOING = frozenset(
    "read reading reread email e-mail make pay clean prep prepare write finish study review do call buy submit check "
    "fix update send meet start plan practice work watch go get book ask print sign apply text reply look find set "
    "the a an my and to for of new first last final".split()
    # and short capitals that are parts of a task, not what it's for ("CATC Assignment 2 PR", "Psych HW")
    + "hw ps pr wa ta oh tbd asap pdf ii iii iv vi am pm".split()
)
ACRONYM = re.compile(r"^[A-Z]{2,6}$")
ANY_COURSE = re.compile(r"\b([A-Za-z]{2,5})\s?(\d{4})\b")
WORD = re.compile(r"[A-Za-z][A-Za-z&-]*")


def subjects(titles: Iterable[str]) -> dict[str, str]:
    """The subjects your to-dos are for, read from their titles: the department of a course code ("Chem" of "Chem
    2090 Problem Set 9"), a short name in capitals ("CATC Assignment 2", "Read Papers for CUAI"), or a first word two
    or more titles share ("Psych website", "Psych WA7"). Keyed by the word in lower case, spelled as you mostly spell
    it ("Math" for "Math read 16.5" and "Prep: Math 1920 Quiz 3")."""
    spellings: dict[str, Counter[str]] = {}
    firsts: Counter[str] = Counter()
    seconds: dict[str, Counter[str]] = {}  # the word after a first word: "Jane" is always "Jane Street"
    sure: set[str] = set()  # a course's department, or a name in capitals: one title is enough
    for title in titles:
        code = ANY_COURSE.search(title)
        if code:
            sure.add(code.group(1).lower())
            spellings.setdefault(code.group(1).lower(), Counter())[code.group(1)] += 1
        words = WORD.findall(title)
        for i, w in enumerate(words):
            first = i == 0 and len(w) <= 6
            if w.lower() in DOING or not (first or ACRONYM.match(w)):
                continue
            spellings.setdefault(w.lower(), Counter())[w] += 1
            firsts[w.lower()] += first
            if first:
                seconds.setdefault(w.lower(), Counter())[words[1] if len(words) > 1 else ""] += 1
            if ACRONYM.match(w):
                sure.add(w.lower())

    def spelled(word: str) -> str:
        name = spellings[word].most_common(1)[0][0]
        after, n = (seconds.get(word) or Counter({"": 0})).most_common(1)[0]
        whole = word not in sure and after[:1].isupper() and after.lower() not in DOING and n == firsts[word]
        return f"{name} {after}" if whole else name

    return {word: spelled(word) for word in spellings if word in sure or firsts[word] >= 2}


def subject_of(title: str, known: dict[str, str]) -> str | None:
    """The subject a to-do is for, from `subjects`: its course code's department, else the first known word in it."""
    code = ANY_COURSE.search(title)
    if code and code.group(1).lower() in known:
        return known[code.group(1).lower()]
    for w in WORD.findall(title):
        if w.lower() in known and w.lower() not in DOING:
            return known[w.lower()]
    return None
