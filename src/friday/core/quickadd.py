"""Quick-add: one line → the fields of an `add` (DESIGN §9.4). Times come out local, as the API speaks."""

import math
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any

from friday.core.calendars import STARTER_CATEGORIES, CategorySettings, category_of
from friday.core.dates import (
    ISO_DATE,
    MONTH_DAY,
    MONTH_NAMES,
    OFFSET_DAYS,
    TOMORROW,
    UNITS_AHEAD,
    WEEKDAY_NAMES,
    month_day,
    next_numbered,
    next_weekday,
    parse_duration,
    parse_time_range,
    read_ahead,
    read_date,
    read_day,
    read_moment,
    time_start,
    word_said,
)
from friday.core.guess import HANDED_IN, fallback_kind, guess_preset, kind_there
from friday.core.presets import kind_called
from friday.core.recurrence import (
    ORDINALS,
    RRULE_DAYS,
    byday,
    day_due_on,
    days_said,
    month_days,
    names_days,
    next_occurrence,
    nth,
    on_last_days,
    read_end,
    read_repeat,
    rule_days,
    rule_parts,
    timetable,
    with_end,
)
from friday.core.textnorm import plain_words
from friday.core.time import CLOCK, UNIT_MIN, clock_time, format_local, local_midnight

# A repeat at a set time is a class only when it says so; "club meeting every tue 7pm" is an event.
CLASSLIKE = re.compile(
    r"\b([a-z]{2,5} ?\d{4}|lecture|lec|discussion|disc|recitation|section|seminar|lab|class)\b", re.IGNORECASE
)

TOKEN = re.compile(r'(?:after|before):"[^"]*"[,.;!]*|\S+')
LENGTH = re.compile(r"^~([0-9.hm]+)(?:-([0-9.hm]+))?$")
BARE_LENGTH = re.compile(r"^\d+(\.\d+)?h(\d+m)?$|^\d+m$")  # `30m`, `2h`, `1.5h`, `1h30m`: a length without `~`
BARE_ELASTIC = re.compile(r"^\d+(\.\d+)?[hm]?-\d+(\.\d+)?[hm]$")  # `30-45m`, `1-2h`: never `3-4pm`, a time
REPEAT_WORDS = {
    "daily": "FREQ=DAILY",
    "weekly": "FREQ=WEEKLY",
    "weekdays": "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR",
    "biweekly": "FREQ=WEEKLY;INTERVAL=2",
    "fortnightly": "FREQ=WEEKLY;INTERVAL=2",
    "monthly": "FREQ=MONTHLY",
    "yearly": "FREQ=YEARLY",
    "annually": "FREQ=YEARLY",
}
DINNER = re.compile(r"\b(dinner|supper)s?\b", re.IGNORECASE)
BREAKFAST = re.compile(r"\bbreakfasts?\b", re.IGNORECASE)
SIX_IN_THE_EVENING = re.compile(r"^([56]):([0-5]\d)(?:-\d{1,2}(?::\d{2})?)?$")  # 6:30, 5:45-7:00: no am or pm, no 06:30
# 7, 7:30, 7:30-9:00: no am or pm, and no 07:30
MORNING_OR_NOT = re.compile(r"^([1-9]|1[0-2])(:\d{2})?(-\d{1,2}(:\d{2})?)?$")
# Meals are routines, and their time range is when they may happen, not a fixed sitting.
MEAL = re.compile(r"\b(breakfast|brunch|lunch|dinner|supper|meal)s?\b", re.IGNORECASE)
# A meal with someone, or out, is a plan at a time, not your meal routine: "dinner with Sam thu 6-9pm".
SOCIAL = re.compile(r"\b(with|w/|out|date)\b|\bw/", re.IGNORECASE)
FLEXIBLE_KINDS = {"Routine", "Habit", "Chore", "Errand"}
SCHOOLWORK = {"Assignment", "Exam prep", "Project", "Reading"}
PER_WINDOW = re.compile(r"^(\d+)x$")
TIMES_A_WEEK = {"once": 1, "twice": 2}  # "twice a week", like "2x a week"
A_WEEK = (("a", "week"), ("per", "week"), ("times", "a", "week"))
WEEKDAY_RANGE = re.compile(r"^([a-z]+)-([a-z]+)$")
TO = ("to", "until", "till", "-")  # what joins two times into a range
THROUGH = ("to", "through", "thru", "-")  # two weekdays; "every mon until fri" is when a repeat ends
ITEM_REF = re.compile(r"^t(\d+)$")
IMPORTANCE = {"!high": 5, "!low": 1} | {f"!{n}": n for n in range(1, 6)}
ENERGY = {"@deep", "@light", "@physical", "@social"}
END_OF_DAY = 23 * 60 + 59
DEFAULT_FIXED_LENGTH_MIN = 60
NO_LENGTH = "no length given; 1 h assumed"

DASHED = re.compile(r"^\d{1,3}-\d{1,3}$")  # "10-20": a day, or pages and problems after a counting word
PAIR = re.compile(r"^\d{1,3}[-/]\d{1,3}$")  # "2-3" pages, "1/2" page
COUNTED = {
    "page",
    "pages",
    "p",
    "pp",
    "pg",
    "pgs",
    "problem",
    "problems",
    "prob",
    "probs",
    "q",
    "qs",
    "question",
    "questions",
    "exercise",
    "exercises",
    "ex",
    "ch",
    "chapter",
    "chapters",
    "chap",
    "section",
    "sections",
    "sec",
    "slides",
    "slide",
    "lecture",
    "lectures",
    "#",
    "nos",
    "no",
    "number",
    "numbers",
    "items",
    "parts",
}
# Which ones of a series, as COUNTED's are: "unit 1-3", "module 1/2", "read act 1-2" (24 Dec, the audit: "unit 1-3
# review" was "unit review", due January 3).
NUMBERED = frozenset("unit units module modules season seasons act acts part level levels volume volumes vol".split())
# Numbered too, but "hw 1-30" may be its day: only a few in a row ("hw 1-3").
A_FEW = frozenset("hw homework lab labs set sets assignment assignments week weeks".split())
# Plurals that two numbers before them don't count: "buy 1-2 groceries" is a day.
NOT_COUNTED = frozenset("groceries taxes notes finals midterms errands chores always sometimes thanks".split())
# What two numbers count when it's said after them: "2-3 pages", "3-4 more problems" (the audit, 23 Dec: "solve 3-4
# problems" was due March 4). Plurals, and the few said in the singular in front of a noun ("a 2-3 page essay"):
# "10-30 lecture notes" is a day.
THINGS = frozenset(
    "page pages pgs paragraph paragraphs sentence sentences word words problems questions exercises chapters sections "
    "slides lectures parts items hour hours hr hrs minute minutes min mins day days week weeks month months year years "
    "time times mile miles km person people sources examples points point articles papers essays videos episodes "
    "poems books songs laps reps sets sips cups drafts sessions students friends guests classes copies pieces "
    "options ideas topics readings tasks things steps emails calls".split()
)
# Numbered too, when two numbers beside a day could else be its hours: "bench reps 8-10 every monday" (24 Dec).
SERIES = COUNTED | NUMBERED | A_FEW | frozenset(
    "rep reps lap laps age ages grade grades step steps episode episodes ep eps topic topics verse verses row rows "
    "paragraph paragraphs line lines figure figures fig example examples tasks articles videos poems essays quizzes "
    "tests tutorials days miles rounds".split()
)  # fmt: skip
WORKED_THROUGH = frozenset("read watch rewatch review finish do study notes for from".split())  # "watch lecture 1-4"
COUNTED_ALONE = COUNTED - {"lecture", "lectures"}  # "ch 8 jan 3"; "guest lecture 8 jan" is on the 8th
DESCRIBED = frozenset("more new other extra short long small big full practice different".split())
# What stands beside the 5th of a month, and not beside the 1st floor or the 3rd edition.
BEFORE_A_DAY = frozenset("on due by from until till".split())
AFTER_A_DAY = frozenset("at from for with in by if when before after until till due every maybe".split())
SEVERAL = ("and", "or", "to", "through")  # "the 1st and 15th"
# Before a length these say when, not how long: "back in 2-3 hours".
NOT_HOW_LONG = frozenset("in within after every last next past".split())
# "the daily news", "my weekly report": which one it is, not how often to do it.
WHICH = frozenset("the a an my our your his her their this that".split())
# Around a length in words, these say it's something else: "at least 8 hours", "2 hours a day", "30 minutes early".
NOT_ITS_LENGTH = (
    NOT_HOW_LONG
    | WHICH
    | frozenset("least most than to over under about around first other another only more each per or at by".split())
)
NOT_A_LENGTH_AFTER = frozenset(
    "of a per each before after early late ago later from away apart long more left ahead behind max limit".split()
)
# The hours of a day as two bare numbers, once their dash is there: "1-4", "11-1", "14-16" on a 24-hour clock.
BARE_HOURS = re.compile(r"^([1-9]|1\d|2[0-3])-([1-9]|1\d|2[0-3])$")
IN_THE_MORNING = {"morning", "mornings"}
AT_NIGHT = {"evening", "evenings", "night", "nights"}
PART_OF_DAY = IN_THE_MORNING | AT_NIGHT | {"afternoon", "afternoons"}
# Longer than this no work is done in one go: "No more than 3h of focused work in a row", the rule everyone starts with.
ONE_SITTING_MIN = 180
# What you go to, whatever it's about: an "essay workshop" isn't the essay, a "group project" is a project. What a thing
# is comes last in English, before "for", "with" and their like.
GONE_TO = frozenset(
    "meeting meetings session sessions workshop workshops presentation presentations seminar conference symposium "
    "hackathon contest competition tournament group club class lab lecture discussion recitation section trip party "
    "talk panel fair demo showcase defense kickoff retreat camp marathon rehearsal shift hours day night".split()
)
# With no word for its kind, this long is work ("thesis 10h Mon 3pm": 25 Dec, the user's yes), but for what you spend a
# day at: the starter categories' words, those above wherever they stand, these, and anything with someone.
NO_KIND_WORK_MIN = 360
A_DAY_AT = GONE_TO | frozenset(
    "with festival convention summit congress workday drive driving ski skiing snowboarding surfing sailing "
    "fishing hunting camping cruise tour visit visiting stay vacation holiday off sleep nap rest fasting "
    "volunteering volunteer babysitting babysit dogsitting housesitting duty call standby rotation clinic surgery "
    "graduation ceremony orientation reunion race match show play tryouts audition parade carnival rave beach "
    "park zoo museum shopping picnic bbq barbecue cookout sleepover regatta tailgate roadtrip road layover ferry "
    "bootcamp bar bat".split()
)
EVENT_WORDS = CategorySettings(categories=STARTER_CATEGORIES)
BEFORE_WHAT_IT_IS_FOR = re.compile(
    r"\b(?:for|with|in|on|at|about|to|of|by|from|and|before|after|this|next)\b|[^\w\s'’&-]"
)
# An exam is sat for its length; these say it's being got ready for.
GETTING_READY = re.compile(r"\b(prep\w*|stud(y|ying)|review\w*|cram\w*|revis(e|ing|ion))\b", re.IGNORECASE)
# After "due" these are words of a title, not a day misspelt: "review due dates 3pm", "due diligence".
DUE_AND = frozenset("date dates item items work diligence".split())


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    kind: str
    value: Any


@dataclass
class ParseResult:
    fields: dict[str, Any] = field(default_factory=dict)
    spans: list[Span] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class Token:
    text: str
    start: int
    end: int
    said: str = ""  # what it reads as, when not its own words: "3pm-4pm" for "3pm to 4pm"

    @property
    def word(self) -> str:
        return self.said or word_said(self.text)


def joined(tokens: list[Token], said_as: Callable[[list[str]], tuple[int, str]]) -> list[Token]:
    """The tokens with each phrase `said_as` knows ("3 PM", "3pm to 4pm") as the one word it is, so it's read wherever
    that is. The audit, 23 Dec: "meeting tomorrow 3pm to 4pm" was "meeting to", today at 4pm; only "from" and
    "between" had a reading of their own."""
    out, i = [], 0
    while i < len(tokens):
        used, said = said_as([t.word for t in tokens[i : i + 4]])
        first, last = tokens[i], tokens[i + used - 1]
        words = " ".join(t.text for t in tokens[i : i + used])
        out.append(Token(words, first.start, last.end, said) if used > 1 else first)
        i += used
    return out


def time_said(words: list[str]) -> tuple[int, str]:
    """How many of these words are one time or range with its am or pm apart ("3 PM", "3-4 p.m."), and it without the
    space; (1, "") for none: "13 pm" and "I am" are only words."""
    if len(words) > 1 and words[1] in ("am", "pm") and words[0][-1:].isdecimal():
        said = words[0] + words[1]
        if time_start(said) is not None:
            return 2, said
    return 1, ""


def range_said(words: list[str]) -> tuple[int, str]:
    """How many of these words are a range, from the first on ("3pm to 4pm", "between 6 and 8pm", "monday through
    friday"), and the range with its dash; (1, "") for none."""
    if len(words) == 4 and words[0] == "between" and words[2] == "and":
        said = f"{words[1]}-{words[3]}"
        if parse_time_range(said) or days_between(said):
            return 4, said
    if len(words) > 1 and words[0] == "between" and parse_time_range(words[1]):
        return 2, words[1]
    if len(words) > 2 and words[1] in TO + THROUGH:
        said = f"{words[0]}-{words[2]}"
        counts = words[2].isdecimal() and words[3:4] and words[3] in THINGS  # "email 9am to 5 people"
        if (words[1] in TO and parse_time_range(said) and not counts) or (words[1] in THROUGH and days_between(said)):
            return 3, said
    if len(words) > 1 and words[0].endswith("-") != words[1].startswith("-") and parse_time_range(words[0] + words[1]):
        return 2, words[0] + words[1]  # "3pm- 4pm"
    return 1, ""


def two_numbers(words: list[str]) -> tuple[int, str]:
    """How many of these words are two bare numbers that may be hours ("1-4", "1 to 4", "between 1 and 4"), and them
    with their dash; (0, "") for none."""
    said = {1: "", 2: "", 3: "", 4: ""}
    if words:
        said[1] = words[0]
    if len(words) > 1 and words[0].endswith("-") != words[1].startswith("-"):
        said[2] = words[0] + words[1]
    if len(words) > 2 and words[1] in TO:
        said[3] = f"{words[0]}-{words[2]}"
    if len(words) > 3 and words[0] == "between" and words[2] == "and":
        said[4] = f"{words[1]}-{words[3]}"
    return next(((n, said[n]) for n in (4, 3, 2, 1) if BARE_HOURS.match(said[n])), (0, ""))


def says_one_day(words: list[str]) -> bool:
    """Whether the words of a date say one day, "fri", "tomorrow", "dec 29", not a stretch of them: "next week"."""
    if words[0] == "in":
        return False
    named = {*WEEKDAY_NAMES, *MONTH_NAMES, *TOMORROW, "today", "tonight"}
    return any(w in named or (w[0].isdecimal() and not w.isdecimal() and not DASHED.match(w)) for w in words)


def days_between(word: str) -> str | None:
    """The days "mon-fri" runs over, as an RRULE's."""
    match = WEEKDAY_RANGE.match(word)
    return byday(word) if match else None


@dataclass(frozen=True)
class When:
    """A moment as said: its day (none for a time alone), its minute (none for a day alone), how many words it took,
    and the word that names the day ("fri", "tonight", "next", "12-24")."""

    day: date | None
    minute: int | None
    used: int
    word: str = ""


def parse(
    text: str,
    now: datetime,
    day_start: int = 4 * 60,
    areas: Iterable[str] = (),
    presets: Iterable[str] = (),
    find_item: Callable[[str], int | None] | None = None,
) -> ParseResult:
    """Parse against the server's local `now`. `find_item` resolves `after:`/`before:` titles when given."""
    known, kinds = list(areas), list(presets)

    def read(tokens: list[Token]) -> Parser:
        parser = Parser(tokens, now, day_start, known, kinds, find_item)
        parser.run()
        return parser

    tokens = [Token(m[0], m.start(), m.end()) for m in TOKEN.finditer(text)]
    parser = read(joined(joined(tokens, time_said), range_said))
    # Two things only the whole line says (24 Dec, the user's answers): that "1-4" is its hours, and that its time is
    # when long work is due. Read again with that said, so both mean just what "1:00-4:00" and "due" do.
    if with_hours := parser.with_bare_hours():
        parser = read(with_hours)
    if with_due := parser.with_work_due():
        again = read(with_due)
        if again.is_work_due(parser.fields["title"]):
            parser = again
    return parser.result


class Parser:
    def __init__(self, tokens: list[Token], now: datetime, day_start: int, areas: list[str],
                 presets: list[str], find_item: Callable[[str], int | None] | None):  # fmt: skip
        self.tokens = tokens
        self.words = [t.word for t in tokens]
        self.today = (now - timedelta(minutes=day_start)).date()
        self.now = now
        self.day_start = day_start
        self.areas = areas
        self.presets = presets
        self.find_item = find_item
        self.result = ParseResult()
        self.fields = self.result.fields
        self.several: dict[int, int] = {}  # where two days of a month are said at once, and in how many words
        self.days = self.words_for_dates()
        self.no_day = False  # a day was said that isn't one: `finish` makes up no other
        self.title_at: list[int] = []  # the tokens left for the title
        self.lone: dict[int, tuple[str, Any]] = {}  # ordinary words that may be a setting: `finish` decides
        self.bare_day = False  # a day with no `due`, as in "groceries sat": a to-do for that day, not coursework
        self.timed = False  # an event's time has been read
        self.event_word = ""  # the word that named the event's day, when one did
        self.timed_length: int | None = None  # a length said after a time (`at 10am 45m`), not a range's
        # A due as said, its day and its time, which may come apart: "due fri by 5pm", "by 5pm due fri".
        self.due_day: date | None = None
        self.due_minute: int | None = None
        self.due_word = ""
        self.week_days: str | None = None  # "mon-fri": days it may be done over, or repeats on once it has a time
        self.first_day: date | None = None  # a repeat's first day, when it isn't today
        self.last_day: date | None = None  # a repeat's end, said before the repeat
        self.for_so_long = False  # a length said with "for": an event's is all of it
        self.length_said = 0  # the length typed, at its longest
        self.length_at: tuple[int, int] | None = None  # the words of one said straight after the time, and how many
        self.ends_as_said = False  # the event's time was a range
        self.release_word = ""  # the word that named the day after "from"

    def run(self) -> None:
        i = 0
        while i < len(self.tokens):
            used = self.read_token(i)
            if used == 0:
                used = self.no_such_day(i) or 1
                self.title_at += range(i, i + used)
            i += used
        self.finish()

    def read_token(self, i: int) -> int:
        word = self.words[i]
        if used := self.read_background(i) or self.read_monthly(i):
            return used
        readers = {"due": self.read_due, "by": self.read_due, "from": self.read_from, "at": self.read_at,
                   "every": self.read_every}  # fmt: skip
        if word in readers:
            return readers[word](i)
        if used := self.read_until(i):
            return used
        if word in REPEAT_WORDS:
            return self.read_repeat_word(i)
        if word == "on" and self.is_one_stretch(i + 1):
            return self.read_weekday_range(i + 1, before=1)
        if word == "on" and i + 1 < len(self.words) and (used := self.read_repeating_days(i + 1, before=1)):
            return used  # "club weekly on tuesdays": the days it repeats on
        if word == "on" and i + 1 < len(self.words) and read_date(self.days, i + 1, self.today):
            return self.span(i, 1, "on", None)  # "salsa on friday": the day is read next; "on" isn't the title
        if word == "on" and self.words[i + 1 : i + 2] == ["weekdays"] and "rrule" not in self.fields:
            return self.span(i, 1, "on", None)  # nor in "run on weekdays" (24 Dec, the audit: it was called "run on")
        if used := self.read_length_apart(i):
            return used
        if BARE_ELASTIC.match(word):
            return self.read_length(i, bare=True)
        if word in IMPORTANCE:
            return self.mark(i, 1, "importance", IMPORTANCE[word])
        if word in ENERGY:
            return self.mark(i, 1, "energy", word[1:])
        if word == "maybe":
            return self.mark(i, 1, "certainty", "tentative")
        if word == "one-sitting":
            return self.mark(i, 1, "shape", "one_sitting")
        if word == "split":
            self.lone[i] = ("shape", "split")
            return 0
        if word.startswith("#") and len(word) > 1:
            return self.read_area(i)
        if word.startswith("+") and len(word) > 1 and not OFFSET_DAYS.match(word) and named(word):  # `+3d` is a day
            self.fields.setdefault("tags", []).append(word[1:])
            return self.span(i, 1, "tag", word[1:])
        if word.startswith("/") and len(word) > 1:
            return self.read_preset(i)
        if word.startswith("~"):
            return self.read_length(i)
        if word.startswith(("after:", "before:")):
            return self.read_dependency(i)
        if days_between(word):
            return self.read_weekday_range(i)
        if used := self.read_repeating_days(i):
            return used
        counted = PER_WINDOW.match(word) or word in TIMES_A_WEEK or word.isdecimal()
        if counted and "rrule" not in self.fields and (used := self.read_times_a_week(i)):
            return used
        if word == "open" and i == len(self.words) - 1 and i > 0:
            return self.mark(i, 1, "amount", "open")  # last word only, so "open bank account" stays a title
        if parse_duration(word) is not None and BARE_LENGTH.match(word):
            return self.read_length(i, bare=True)
        return self.read_bare_moment(i)

    def span(self, i: int, used: int, kind: str, value: Any) -> int:
        self.result.spans.append(Span(self.tokens[i].start, self.tokens[i + used - 1].end, kind, value))
        return used

    def read_background(self, i: int) -> int:
        """`laundry every week ~2h runs by itself`: a task that runs on its own once started (the "Runs by itself"
        switch): only the quarter hour to start it is planned, and other work goes on top of the rest."""
        for phrase in (("runs", "by", "itself"), ("by", "itself"), ("in", "the", "background")):
            if tuple(self.words[i : i + len(phrase)]) == phrase:
                return self.mark(i, len(phrase), "background", True)
        if self.words[i] == "background":
            self.lone[i] = ("background", True)
        return 0

    def mark(self, i: int, used: int, name: str, value: Any) -> int:
        self.fields[name] = value
        return self.span(i, used, name, value)

    def read_when(self, i: int) -> When | None:
        """The day, the time, or both, said from words[i] on; a time may come before its day ("5pm fri")."""
        found = read_moment(self.days, i, self.today) if i < len(self.words) else None
        if not found:
            return None
        day, minute, used = found
        if time_start(self.words[i]) is None:
            return When(day, minute, used, self.day_word(i))
        # "6:15-7:30 friday": a range and its day are read one after the other
        j = i + 1
        after = None
        if not parse_time_range(self.words[i]) and j < len(self.words):
            after = read_date(self.days, j, self.today)
        return When(after[0], minute, 1 + after[1], self.day_word(j)) if after else When(None, minute, 1)

    def day_word(self, i: int) -> str:
        """The word that says the day at words[i], when one does: "fri", "this fri", "the 5th" (`comes_again`). A date
        in more words, "fri jan 8", comes once."""
        found = read_date(self.days, i, self.today)
        said = [w for w in self.days[i : i + (found[1] if found else 1)] if w not in ("this", "the")]
        return said[0].partition("@")[0] if len(said) == 1 else "date"

    def moment_after(self, i: int) -> When | None:
        """What's said after the keyword words[i]."""
        when = self.read_when(i + 1)
        if when and when.day:
            self.warn_if_ambiguous(self.words[i + 1], when.day)
        return when

    def due_after(self, i: int) -> When | None:
        """What a due says after words[i]. "Due 11:59" is that night, as assignment pages write it (the audit, 23 Dec),
        but not on a 24-hour clock, where 11:59 is before noon."""
        when = self.moment_after(i)
        if when and CLOCK.get() == "12h" and any(self.typed_bare(i + 1 + n, "11:59") for n in range(when.used)):
            return replace(when, minute=END_OF_DAY)
        return when

    def typed_bare(self, i: int, time: str) -> bool:
        """Whether words[i] is this time as someone types it, not one written out after a full date (`format_line`)."""
        return self.words[i].rpartition("@")[2] == time and not (i > 0 and ISO_DATE.match(self.words[i - 1]))

    def words_for_dates(self) -> list[str]:
        """The words as dates are read in them: without numbers that count things ("2-3 pages") or say which one
        ("the 1st floor")."""
        days = ["" if self.is_count(i) else word for i, word in enumerate(self.words)]
        i = 0
        while i < len(days):
            used = self.ordinals(i)
            is_day = used > 0 and self.is_a_day(i, i + used)
            if is_day and used > 1 + (self.words[i] == "the"):
                self.several[i] = used
            if is_day and i not in self.several:
                days[i + used - 1] = days[i + used - 1].replace("first", "1st")
            else:
                days[i : i + used] = [""] * used
            i += used or 1
        return days

    def ordinals(self, i: int) -> int:
        """How many words from words[i] on say days by their numbers: "5th", "the 5th", "the 1st and 15th"."""
        words, used = [*self.words, "", "", ""], 0
        while True:
            at = i + used + (used > 0 and words[i + used] in SEVERAL)
            at += words[at] == "the"
            if words[at] != "first" and (words[at] in ORDINALS or nth(words[at]) is None):
                return used
            used = at + 1 - i

    def is_a_day(self, start: int, stop: int) -> bool:
        """Whether the ordinal at words[start:stop] is a day, not which one it is: a month beside it, or "on", "due" or
        a time, and then no noun after it (23 Dec, after the audit: "rent on the 1st 9am" was today at 9; "the 1st
        floor", "3rd edition" and "the 2nd lab" are only words)."""
        words = [*self.words, "", "", ""]
        before, after = words[start - 1] if start else "", words[stop]
        if before in MONTH_NAMES or after in MONTH_NAMES:
            return True
        if after == "of":
            return words[stop + 1] in MONTH_NAMES or "month" in words[stop + 1 : stop + 3]
        timed = time_start(words[stop + (after in ("at", "from"))]) is not None
        said = before in BEFORE_A_DAY or before in WEEKDAY_NAMES
        if words[stop - 1] != "first" and int(words[stop - 1][:-2]) <= 31 and not before.endswith(("'s", "’s")):
            said = said or timed or time_start(before) is not None
        ended = timed or not after or self.tokens[stop - 1].text[-1] in ",.;" or parse_duration(after) is not None
        return said and (ended or after.partition(":")[0] in AFTER_A_DAY or after[0] in "#+!~@/(-")

    def no_such_day(self, i: int) -> int:
        """`party feb 30 7pm`, `rent on the 1st and 15th 9am`: a day that isn't one. How many words say it: they stay
        in the title, and it says so (23 Dec, after the audit: both were today)."""
        used = self.several.get(i, 0)
        if not used and (found := read_day(self.days, i, self.today)) and found[0] is None:
            used = found[1]
        after = self.words[i + used] if i + used < len(self.words) else ""
        if not used or (DASHED.match(self.words[i]) and time_start(after) is None):  # "problem set 2-30"
            return 0
        due = {"due", "by"} & set(self.words[max(0, i - 2) : i]) or (self.due_minute is not None and not self.due_day)
        self.not_a_day(i, used, "it has no due" if due else "it's left in the title")
        return used

    def not_a_day(self, i: int, used: int, so: str) -> None:
        said = " ".join(t.text for t in self.tokens[i : i + used]).rstrip(",.;!")
        self.result.warnings.append(f"“{said}” isn't a day Friday knows, so {so}")
        self.no_day = True

    def is_count(self, i: int) -> bool:
        """Whether words[i] is two numbers of things ("2-3 pages", "3-4 more problems", "pages 10-20", "1/2 of it"),
        not a day; or the one after what it counts, before a month ("ch 8 jan 3")."""
        word, before = self.words[i], self.words[i - 1].rstrip(".") if i else ""
        if word.isdecimal() and before in COUNTED_ALONE:
            return i + 1 < len(self.words) and self.words[i + 1] in MONTH_NAMES
        dashed = bool(DASHED.match(word))
        if dashed and before in COUNTED:
            return True
        if not PAIR.match(word):
            return False
        after = self.words[i + 1 : i + 3]
        if after and (after[0] in THINGS or (after[0] in DESCRIBED and after[-1] in THINGS)):
            return True
        first, last = re.split("[-/]", word)
        if first[0] == "0" or last[0] == "0" or (after and (after[0] in ("at", "from") or time_start(after[0]))):
            return False  # "lab 01-03", "lab 1-2 3pm": its day
        if after[:1] == ["of"]:
            return True
        low, high = int(first), int(last)
        few = low < high <= 12 and (low == 1 or high <= max(2 * low, low + 2))
        if before in NUMBERED or (before in COUNTED and "lecture" not in before):
            return low < high if dashed else few
        if before in A_FEW:
            return dashed and few and low < 10
        counted = i > 0 and bool(after) and self.is_plural(i + 1)
        return counted and (low < high <= max(2 * low, low + 2) if dashed else low < high <= 5)

    def is_plural(self, i: int) -> bool:
        """Whether words[i] is plain things a number can count: "lemons", "loads"; not "Chris", "bus" or "mondays"."""
        word, typed = self.words[i], self.tokens[i].text
        named_day = word in WEEKDAY_NAMES or word[:-1] in WEEKDAY_NAMES
        plain = re.fullmatch(r"[a-z]{2,}[^\Wiusc]s", word) and typed[0].islower()
        return bool(plain) and not named_day and word not in NOT_COUNTED

    def clock_day(self, minute: int) -> date:
        """The day a bare clock time is on: today's planning day, its small hours being the next calendar day (2am is
        after midnight); after midnight, a time already gone is on the new day (at 1am, "at 9am" was yesterday)."""
        if minute < self.day_start:
            return self.today + timedelta(days=1)
        if self.now.date() != self.today and on_clock(self.today, minute) < self.now:
            return self.now.date()
        return self.today

    def day_for(self, day: date | None, word: str, minute: int) -> date:
        """The day a time is on, its day said as `word`. Tonight's small hours are after midnight, as a time's alone
        are (the audit, 23 Dec: "party tonight 1am" was 19 hours ago); "today 1am" is today's, as said."""
        if day is None or word == "tonight" or (word == "today" and minute >= self.day_start):
            return self.clock_day(minute)
        return day

    def read_due(self, i: int) -> int:
        at = i
        while self.words[i] == "due" and self.words[at + 1 : at + 2] in (["on"], ["at"], ["by"], ["back"]):
            at += 1  # "due on friday", "due by 5pm", "books due back 5pm"
        if self.words[at + 1 : at + 2] == ["in"]:
            # "due in 2 hours": that long from now, as the due picker reads it; only after "due" or "by", since
            # "finish essay in 2 hours" may be how long it takes. Days and weeks are dates (read_date).
            ahead = read_ahead(self.words[at + 2 : at + 4])
            if ahead and ahead[1] in "mh":
                try:
                    due = self.now + timedelta(minutes=round(ahead[0] * (60 if ahead[1] == "h" else 1)))
                except OverflowError:  # past the year 9999: no due, left in the title
                    return 0
                self.due_day, self.due_minute, self.due_word = due.date(), due.hour * 60 + due.minute, "in"
                return self.due_said(i, at - i + 2 + ahead[2])
        if used := self.read_due_stretch(i, at) or self.read_due_repeat(i, at):
            return used
        when = self.due_after(at)
        if not when:
            return self.due_unread(i, at)
        if when.day is not None and when.day != self.due_day:
            self.give_back_the_day()
        self.keep_due(when)
        return self.due_said(i, at - i + 1 + when.used)

    def give_back_the_day(self) -> None:
        """A day read as the due before "due" said another is the title's: "hw 1-3 due fri" (24 Dec, the audit: it was
        saved as "hw", with nothing said)."""
        if self.bare_day:
            self.back_to_title("due_local")
            self.bare_day, self.due_day = False, None

    def due_unread(self, i: int, at: int) -> int:
        """`due flurbday 5pm`, `due every flurbday 5pm`: a day that isn't one, then a time. All left in the title, with
        a word on why, and no event at 5pm today (the audit, 23 Dec: `finish`)."""
        every = self.words[at + 1 : at + 2] == ["every"]  # read_every has said why
        time = at + 2 + every
        time += self.words[time : time + 1] in (["at"], ["by"])
        if self.words[i] != "due" or time >= len(self.words) or time_start(self.words[time]) is None:
            return 0
        if self.words[at + 1] in DUE_AND:
            return 0
        self.no_day = True
        if not every and not self.several.get(at + 1) and not read_day(self.days, at + 1, self.today):
            self.not_a_day(at + 1, 1, "it has no due")
        return 0

    def is_one_stretch(self, i: int) -> bool:
        """Whether words[i] is days from one to another, once: "on sat-sun", "due sat-sun" (24 Dec, the audit: they came
        back every weekend, for good). A line that says it repeats, or lists more days, has them every week."""
        if i >= len(self.words) or not days_between(self.words[i]) or days_said(self.words, i)[1] > 1:
            return False
        return not {"every", *REPEAT_WORDS} & set(self.words)

    def read_due_stretch(self, i: int, at: int) -> int:
        """`essay due sat-sun`: due as the last of those days ends, or at the time said after them."""
        if not self.is_one_stretch(at + 1):
            return 0
        first, _, last = self.words[at + 1].partition("-")
        day = next_weekday(next_weekday(self.today, WEEKDAY_NAMES[first]), WEEKDAY_NAMES[last])
        after = at + 2 + (self.words[at + 2 : at + 3] in (["at"], ["by"]))
        when = self.due_after(after - 1)
        timed = when if when and when.day is None else None
        self.give_back_the_day()
        self.keep_due(When(day, timed and timed.minute, 1, last))
        return self.due_said(i, after + timed.used - i if timed else at + 2 - i)

    def read_due_repeat(self, i: int, at: int) -> int:
        """`due every friday 5pm`, `due fridays`: work due at that time on each of those days (the audit, 23 Dec: it
        was an event of an hour called "pset due")."""
        used = self.read_a_repeat(at + 1) if at + 1 < len(self.words) else 0
        if not used:
            return 0
        if self.due_day is not None and day_due_on(on_last_days(self.fields["rrule"]), self.due_day) != self.due_day:
            self.give_back_the_day()
        after = at + 1 + used
        joined_by = self.words[after : after + 1] in (["at"], ["by"])
        when = self.due_after(after + joined_by - 1)
        if when and (when.minute is not None or when.word in WEEKDAY_NAMES):
            self.keep_due(when)
            after += joined_by + when.used
        elif self.due_day is None and self.due_minute is None:
            self.due_minute = END_OF_DAY
        return self.due_said(i, after - i)

    def read_a_repeat(self, i: int) -> int:
        word = self.words[i]
        if word == "every":
            return self.read_every(i)
        if word in REPEAT_WORDS:
            return self.read_repeat_word(i)
        return self.read_monthly(i) or self.read_repeating_days(i)

    def keep_due(self, when: When) -> None:
        """What a due says, beside what it said before: the day of one part and the time of the other (the audit, 23
        Dec: "due fri by 5pm" was due today at 5pm)."""
        if when.day is not None or when.minute is None:
            self.due_day, self.due_word = when.day, when.word
        if when.minute is not None:
            self.due_minute = when.minute

    def due_said(self, i: int, used: int) -> int:
        self.bare_day = False
        return self.mark(i, used, "due_local", format_local(self.settled_due()))

    def settled_due(self) -> datetime:
        """The due as said so far. A time or a weekday already gone is the next one: "due 2pm" said at 3 is tomorrow's,
        as the due picker reads it (the audit, 23 Dec), and "due fri 5pm" said at 2am Saturday is next Friday's, not
        Saturday's (28 Nov, a pipeline test run that night)."""
        minute = END_OF_DAY if self.due_minute is None else self.due_minute
        if self.due_word == "tonight" and self.is_evening(minute):
            minute = (minute + 12 * 60) % 1440
        if self.due_day is None:
            due = on_clock(self.clock_day(minute), minute)
            return due + timedelta(days=1) if due < self.now else due
        due = on_clock(self.day_for(self.due_day, self.due_word, minute), minute)
        if due < self.now and (again := comes_again(self.due_word, due.date())):
            return due + (again - due.date())
        if due < self.now and self.now.date() != self.today and due.date() == self.today:
            return due + timedelta(days=1)  # "due today" at 1am: the day that's begun, not the one just gone (8 Nov)
        return due

    def read_from(self, i: int) -> int:
        """`from fri` (released then), or `from 6:15 to 7:30` / `from fri 9am-5pm`: an event's times."""
        if i + 1 < len(self.words) and days_between(self.words[i + 1]):
            return self.read_weekday_range(i + 1, before=1)
        when = self.moment_after(i)
        if not when:
            return 0
        if parse_time_range(self.words[i + when.used]):
            return self.fixed_at(i, when, when.used + 1)
        self.release_word = when.word
        minute = self.day_start if when.minute is None else when.minute
        release = on_clock(self.day_for(when.day, when.word, minute), minute)
        return self.mark(i, when.used + 1, "release_local", format_local(release))

    def read_at(self, i: int) -> int:
        when = self.moment_after(i)
        return self.fixed_at(i, when, when.used + 1) if when and when.minute is not None else 0

    def read_bare_moment(self, i: int) -> int:
        """A day with a time and no keyword, as in `call mom sat 3pm 30m`, is an `at`; a day alone, as in
        `groceries sat`, is when it's due."""
        when = self.read_when(i)
        if not when:
            return 0
        if when.minute is not None:
            return self.fixed_at(i, when, when.used)
        assert when.day is not None
        if (when.day - self.today).days > 90 and (DASHED.match(self.words[i]) or self.is_part_of(i)):
            return 0  # "lab 2-5" in October isn't next February (audit, 8 Nov), nor "1/2 essay" in May next January
        if self.timed and not self.bare_day and not self.event_word:  # "salsa 6:15-7:30 friday": the times' day
            self.event_word = when.word
            self.move_to(when.day, when.word)
            return self.span(i, when.used, "on", when.day.isoformat())
        if self.is_the_test(i):
            return 0
        if "due_local" in self.fields and self.due_day is None and self.due_minute is not None:
            self.keep_due(when)  # "by 5pm ~2h fri": the due's day
            return self.due_said(i, when.used)
        if "due_local" in self.fields or "start_local" in self.fields:
            return 0
        self.keep_due(when)
        used = self.due_said(i, when.used)
        self.bare_day = True
        return used

    def is_part_of(self, i: int) -> bool:
        """Whether words[i] may be part of what follows: "finish 1/2 essay", not "dentist on 1/4" or "dentist 1/4"."""
        part = re.match(r"^([1-4])/([2-5])$", self.words[i])
        after = self.words[i + 1] if i + 1 < len(self.words) else ""
        more = after and after not in AFTER_A_DAY and after[0] not in "#+!~@/(-"
        return bool(part and part[1] < part[2] and more and self.words[max(0, i - 1)] != "on")

    def is_the_test(self, i: int) -> bool:
        """`register for SAT`: the test, unless "on" or a time is beside it or the whole line is in capitals."""
        shouted = all(t.text == t.text.upper() for t in self.tokens)
        return self.tokens[i].text.rstrip(",.;!") == "SAT" and not shouted and self.words[max(0, i - 1)] != "on"

    def read_times_a_week(self, i: int) -> int:
        """`3x a week`, `3 times a week`, `twice a week`: that many each week."""
        word = self.words[i]
        count = TIMES_A_WEEK.get(word) or (int(word) if word.isdecimal() else int(word[:-1]))
        for tail in A_WEEK:
            if tuple(self.words[i + 1 : i + 1 + len(tail)]) == tail and not (word.isdecimal() and tail[0] != "times"):
                self.fields["rrule"] = "FREQ=WEEKLY"
                if count > 1:
                    self.fields["per_window"] = count
                return self.span(i, 1 + len(tail), "repeat", "FREQ=WEEKLY")
        return 0

    def fixed_at(self, i: int, when: When, used: int) -> int:
        """A fixed item from `when`; its length is the time range it was given (`3-4pm`), a following `for DUR`,
        or a bare `DUR`. A second time never replaces the first: it stays in the title (the audit, 23 Dec), its length
        with it."""
        if when.minute is None:
            return 0
        length = timed_length = length_at = None
        if span := parse_time_range(self.words[i + used - 1]):
            length = span[1] - span[0]
        elif said := self.length_after(i + used):
            length = timed_length = said[0]
            length_at = (i + used, said[1])
            used += said[1]
        if self.timed:
            self.title_at += range(i, i + used)
            return used
        self.timed_length, self.ends_as_said = timed_length, span is not None
        if timed_length and length_at:
            self.length_said, self.length_at = timed_length, length_at
            self.for_so_long = self.for_so_long or self.words[length_at[0]] == "for"
        if length is None:
            length = DEFAULT_FIXED_LENGTH_MIN
            self.result.warnings.append(NO_LENGTH)
        moment = on_clock(self.day_for(when.day, when.word, when.minute), when.minute)
        try:
            start, end = format_local(moment), format_local(moment + timedelta(minutes=length))
        except OverflowError:  # past the year 9999: no time, left in the title
            return 0
        self.timed, self.event_word = True, when.word
        self.fields["start_local"], self.fields["end_local"] = start, end
        return self.span(i, used, "at", self.fields["start_local"])

    def read_repeat_word(self, i: int) -> int:
        """`daily`, `monthly on the 1st`; "the daily news" is only news (the audit, 23 Dec)."""
        if "rrule" in self.fields or (i > 0 and self.words[i - 1] in WHICH):
            return 0
        rule, used = REPEAT_WORDS[self.words[i]], 1
        on = self.words[i] == "monthly" and self.words[i + 1 : i + 2] and not self.words[i + 1].isdecimal()
        if on and (days := month_days(self.words, i + 1)):
            rule, used = f"{rule};{days[0]}", 1 + days[1]
        return self.mark(i, used, "rrule", rule)

    def read_monthly(self, i: int) -> int:
        """`rent on the 1st of every month`."""
        if "rrule" in self.fields or not (self.words[i] in ("on", "the") or nth(self.words[i])):
            return 0
        days = month_days(self.words, i)
        if not days or days[2] not in ("every", "each"):
            return 0
        self.fields["rrule"] = f"FREQ=MONTHLY;{days[0]}"
        return self.span(i, days[1], "repeat", self.fields["rrule"])

    def read_repeating_days(self, i: int, before: int = 0) -> int:
        """Days that say a repeat without "every" (8 Nov, a user: events made by hand didn't repeat): a plural,
        "mondays", "tuesdays and thursdays", or two days or more, "gym mon wed fri 7am". One day alone, "salsa friday",
        is that one day. After "weekly" they're the days it repeats on. `before`: words already read ("on")."""
        days, used, plural = days_said(self.words, i)
        if not days or (len(days) < 2 and not plural):
            return 0
        _, short, sure = timetable(self.words, i)
        if short and not sure and not self.says_a_time():
            return 0  # "watch TR trailer", "store run sat/sun": days only beside a time
        rule = self.fields.get("rrule", "")
        if rule and (not rule.startswith("FREQ=WEEKLY") or "BYDAY=" in rule):
            return 0  # a repeat already says its days
        self.fields["rrule"] = (rule or "FREQ=WEEKLY") + ";BYDAY=" + ",".join(days)
        return self.span(i - before, used + before, "repeat", self.fields["rrule"])

    def read_until(self, i: int) -> int:
        """`chess every wed 7pm-9pm until dec 10`: the repeat's end, wherever it's said (the audit, 23 Dec: it had none,
        and began two months late)."""
        if self.words[i] not in ("until", "till"):
            return 0
        if self.says_a_time():
            self.repeat_on_the_week()  # "gym mon-fri 7am until dec 10"
        if "rrule" in self.fields:
            ended = read_end(self.words, i, self.today, self.fields["rrule"])
            return self.mark(i, ended[1], "rrule", ended[0]) if ended else 0
        # "yoga until jan 29 every tue 6pm" (24 Dec, the audit: it began in February and never ended)
        found = read_date(self.words, i + 1, self.today) if i + 1 < len(self.words) else None
        if not found or not self.repeats_from(i + 1 + found[1]):
            return 0
        self.last_day = found[0]
        return self.span(i, 1 + found[1], "rrule", found[0].isoformat())

    def repeats_from(self, i: int) -> bool:
        """Whether the words from words[i] on say a repeat."""
        rest = Parser(self.tokens[i:], self.now, self.day_start, self.areas, self.presets, None)
        rest.run()
        return "rrule" in rest.fields or (rest.week_days is not None and self.says_a_time())

    def says_a_time(self) -> bool:
        return any(time_start(w) is not None for w in self.words)

    def read_every(self, i: int) -> int:
        if i + 1 >= len(self.words):
            return 0
        found = read_repeat(self.words, i + 1, self.today)
        if not found:
            said = f"“every {self.words[i + 1]}” isn't a repeat Friday knows, so it won't repeat"
            if said not in self.result.warnings:
                self.result.warnings.append(said)
            return 0
        rule, used = found
        used += 1
        self.fields["rrule"] = rule
        if i + used < len(self.words) and (match := PER_WINDOW.match(self.words[i + used])):
            self.fields["per_window"] = int(match[1])
            used += 1
        return self.span(i, used, "repeat", rule)

    def read_area(self, i: int) -> int:
        typed = self.tokens[i].text[1:].rstrip(",.;!")  # "#bio," is the tag bio (24 Dec, the audit: it made "bio,")
        known = next((a for a in self.areas if "".join(plain_words(a)) == "".join(plain_words(typed))), None)
        if known is None and not named(typed):
            return 0  # "lab #3" is the third lab, not a tag called "3" (the audit, 23 Dec)
        self.fields["area"] = known or typed
        if known is None:
            self.result.warnings.append(f"new area {typed}")
        return self.span(i, 1, "area", {"name": known or typed, "new": known is None})

    def read_preset(self, i: int) -> int:
        said = self.words[i][1:]
        typed = said.replace("-", " ").replace("_", " ")
        known = kind_called(said, self.presets) or kind_called(typed, self.presets)
        if known is None:
            self.result.warnings.append(f"unknown preset /{typed}")
            return 0
        return self.mark(i, 1, "preset", known)

    def read_length_apart(self, i: int) -> int:
        """`2-3 hours`, `for 30-45 min`, `2 hours`, `for half an hour`: a length with its unit a word away."""
        j = i + (self.words[i] == "for")
        if said := self.length_in_words(j, after_for=j > i):
            self.for_so_long = self.for_so_long or j > i
            return self.keep_length(i, said[0], None, j - i + said[1])
        unit = UNITS_AHEAD.get(self.words[j + 1], "") if j + 1 < len(self.words) else ""
        if unit not in ("h", "m") or not DASHED.match(self.words[j]):
            return 0
        if i > 0 and self.words[i - 1] in NOT_HOW_LONG:
            return 0
        return self.set_length(i, f"~{self.words[j]}{unit}", j + 2 - i)

    def length_after(self, i: int) -> tuple[int, int] | None:
        """How long an event is, said at words[i], straight after its time ("45m", "for 45m", "2 hours", "for 2
        hours"), and the words used (24 Dec, the audit: "meeting 3pm for 2 hours" was an hour)."""
        said_for = self.words[i : i + 1] == ["for"]
        word = self.words[i + said_for] if i + said_for < len(self.words) else ""
        length = parse_duration(word) if said_for or BARE_LENGTH.match(word) else None
        if length is not None:
            return length, 1 + said_for
        said = self.length_in_words(i + said_for, after_for=said_for, after_time=not said_for)
        return (said[0], said[1] + said_for) if said else None

    def length_in_words(self, i: int, after_for: bool = False, after_time: bool = False) -> tuple[int, int] | None:
        """The minutes words[i] on say, and the words used; None when they may say something else: "2 hours a day",
        "30 minutes early", "the 2 hour exam". "An hour" is a length only after "for" or a time: "wait an hour"."""
        about = after_for and self.words[i : i + 1] in (["about"], ["around"])
        i += about
        said = minutes_said(self.words, i)
        if not said:
            return None
        after = self.words[i + said[1]] if i + said[1] < len(self.words) else ""
        if after in NOT_A_LENGTH_AFTER:
            return None
        alone = not after_for and not after_time
        if alone and (self.words[i] in ("a", "an", "one", "half") or (i and self.is_not_long(self.words[i - 1]))):
            return None
        # "prep for 2 hour exam", "a 5 minute speech": which one it is; "study 2 hour" and "study 1 hour fri" aren't
        one = self.words[i + said[1] - 1] in ("min", "hr", "hour", "minute")
        if one and not after_time and self.is_title_word(i + said[1]):
            return None
        return said[0], said[1] + about

    def is_not_long(self, before: str) -> bool:
        """Whether a word before "2 hours" makes it something else: "in 2 hours", "at least 2 hours", "3x 20 min"."""
        return before in NOT_ITS_LENGTH or before[-1:].isdecimal() or bool(PER_WINDOW.match(before))

    def is_title_word(self, i: int) -> bool:
        """Whether words[i] is a plain word, not a day, a time, a repeat or another setting."""
        word = self.words[i] if i < len(self.words) else ""
        if not word or word in AFTER_A_DAY or word in REPEAT_WORDS or word in ("on", "maybe", "open", "split"):
            return False
        a_day = read_day(self.days, i, self.today) or days_said(self.words, i)[0]
        return not a_day and time_start(word) is None and word[0] not in "#+!~@/("

    def read_length(self, i: int, bare: bool = False) -> int:
        return self.set_length(i, self.words[i] if not bare else "~" + self.words[i], 1)

    def set_length(self, i: int, said: str, used: int) -> int:
        match = LENGTH.match(said)
        if not match:
            return 0
        if match[2] and match[1].replace(".", "").isdecimal():  # `30-45m`: the unit is said once, at the end
            match = LENGTH.match(f"~{match[1]}{match[2][-1]}-{match[2]}")
            assert match is not None
        low = parse_duration(match[1])
        high = parse_duration(match[2]) if match[2] else None
        if low is None or (match[2] and (high is None or high < low)):
            return 0
        return self.keep_length(i, low, high, used)

    def keep_length(self, i: int, low: int, high: int | None, used: int) -> int:
        # The last length typed wins, so a fixed and an elastic length never both survive.
        self.fields.pop("length_min", None)
        self.fields.pop("elastic_min", None)
        self.length_said = high or low
        if high is None:
            self.fields["length_min"] = low
            return self.span(i, used, "length", low)
        self.fields["elastic_min"] = (low, high)
        return self.span(i, used, "length", [low, high])

    def read_dependency(self, i: int) -> int:
        kind, _, target = self.tokens[i].text.rstrip(",.;!").partition(":")
        target = target.strip('"')
        if not target:
            return 0
        if match := ITEM_REF.match(target.lower()):
            ref: int | str = int(match[1])
        else:
            ref = self.find_item(target) if self.find_item else None
            if ref is None:
                ref = target
                if self.find_item:
                    self.result.warnings.append(f"unknown dependency {target}")
        self.fields.setdefault(kind.lower(), []).append(ref)
        return self.span(i, 1, kind.lower(), ref)

    def read_weekday_range(self, i: int, before: int = 0) -> int:
        """`store run sat-sun`: done some time over those days; with a time it repeats on them (`finish`)."""
        first, _, last = self.words[i].partition("-")
        start = next_weekday(self.today, WEEKDAY_NAMES[first])
        self.week_days = byday(self.words[i])
        self.due_day, self.due_minute, self.due_word = next_weekday(start, WEEKDAY_NAMES[last]), None, ""
        self.bare_day = False
        self.fields["release_local"] = format_local(on_clock(start, self.day_start))
        self.fields["due_local"] = format_local(on_clock(self.due_day, END_OF_DAY))
        return self.span(i - before, 1 + before, "window", [self.fields["release_local"], self.fields["due_local"]])

    def warn_if_ambiguous(self, word: str, day: date) -> None:
        match = MONTH_DAY.match(word)
        if match and int(match[1]) <= 12 and int(match[2]) <= 12 and match[1] != match[2]:
            self.result.warnings.append(f"{word} read as {month_day(day)}")

    def move_to(self, day: date, word: str = "") -> None:
        """An event's times, on this day, its length kept: `party 11pm 2h sat` ends at 1am Sunday, not 1am Saturday
        (it ended before it began, 27 Oct). `word`: how the day was said, if it was (`day_for`)."""
        if "start_local" not in self.fields:
            return
        start = datetime.fromisoformat(self.fields["start_local"])
        day = self.day_for(day, word, start.hour * 60 + start.minute)
        moved = datetime.combine(day, start.time())
        try:
            end = moved + (datetime.fromisoformat(self.fields.get("end_local") or self.fields["start_local"]) - start)
        except OverflowError:  # an end past the year 9999: the times stay where they were
            return
        if "end_local" in self.fields:
            self.fields["end_local"] = format_local(end)
        self.fields["start_local"] = format_local(moved)

    def finish(self) -> None:
        # "lab every thursday 1-4" may be its hours, not January 4 (24 Dec, the audit); "11-02" and "10-30" can't be
        hours = bool(BARE_HOURS.match(self.due_word)) and names_days(self.fields.get("rrule", ""))
        # "flowers tomorrow for the party sat 3pm": the time has its own day
        if self.bare_day and (self.event_word or hours):
            self.fields.pop("due_local")
            self.back_to_title("due_local")
            self.bare_day, self.due_day = False, None
        # "salsa on friday from 6:15 to 7:30": the day was read before its times, as a due; it's the event's day.
        if self.bare_day and "start_local" in self.fields and "due_local" in self.fields:
            self.event_word = self.due_word
            self.move_to(datetime.fromisoformat(self.fields.pop("due_local")).date(), self.due_word)
            self.bare_day = False
        if self.timed:
            self.repeat_on_the_week()
        if self.no_day and "rrule" not in self.fields:
            self.leave_times_without_a_day()
        if self.last_day and "rrule" in self.fields and not {"UNTIL", "COUNT"} & set(rule_parts(self.fields["rrule"])):
            self.fields["rrule"] = with_end(self.fields["rrule"], self.last_day)
        self.settle_lone_words()
        self.in_the_evening()
        self.breakfast_in_the_morning()
        self.midnight_ends_its_day()
        self.next_time_it_comes()
        self.result.spans.sort(key=lambda s: s.start)
        self.fields["title"] = " ".join(self.tokens[i].text for i in self.title_at)
        if not self.title_at:
            self.result.warnings.append("no title")
        self.last_its_length()
        sized = "length_min" in self.fields or "elastic_min" in self.fields
        windowed = sized and self.range_as_window()
        if "preset" not in self.fields:
            guessed = "Errand" if windowed and not MEAL.search(self.fields["title"]) else self.inferred_preset()
            self.fields["preset"] = kind_there(guessed, self.presets) if self.presets else guessed
        if self.fields["preset"] in FLEXIBLE_KINDS:
            self.range_as_window()
        if self.fields["preset"] == "Routine" and "rrule" in self.fields and "due_local" not in self.fields:
            self.result.warnings.append(
                "no time window, so it can land any time of day; "
                f"add one like {clock_time('11:30')}-{clock_time('14:00')}"
            )
        self.set_amount()
        self.start_on_its_day()
        if "rrule" in self.fields:
            self.fields["dtstart_local"] = self.fields.get("start_local") or format_local(
                self.series_start_date() + timedelta(minutes=self.day_start)
            )

    def repeat_on_the_week(self) -> None:
        """`gym mon-fri 7am`: every one of those days at that time, as "gym mon wed fri 7am" is (the audit, 23 Dec: it
        was one event, that morning)."""
        rule = self.fields.get("rrule")
        if not self.week_days or rule not in (None, "FREQ=WEEKLY", "FREQ=DAILY"):
            return
        self.fields["rrule"] = f"FREQ=WEEKLY;BYDAY={self.week_days}"
        for name in ("release_local", "due_local"):
            self.fields.pop(name, None)
        self.due_day = None
        self.result.spans = [
            replace(s, kind="repeat", value=self.fields["rrule"]) if s.kind == "window" else s
            for s in self.result.spans
        ]

    def leave_times_without_a_day(self) -> None:
        """`party feb 30 7pm`: 7pm on a day that isn't one is not today's; it stays in the title beside it."""
        if self.timed and not self.event_word:
            self.timed, self.timed_length = False, None
            del self.fields["start_local"], self.fields["end_local"]
            self.back_to_title("at")
            self.result.warnings = [w for w in self.result.warnings if w != NO_LENGTH]
        if self.due_minute is not None and self.due_day is None:
            self.due_minute = None
            self.fields.pop("due_local", None)
            self.back_to_title("due_local")

    def back_to_title(self, kind: str) -> None:
        """What was read as this is the title's again, as typed."""
        for span in [s for s in self.result.spans if s.kind == kind]:
            self.result.spans.remove(span)
            self.title_at += [i for i, t in enumerate(self.tokens) if span.start <= t.start < span.end]
        self.title_at.sort()

    def in_the_evening(self) -> None:
        """Dinner at 7:30, with no am or pm, is the evening's, as 6:15 is anything's (the audit, 23 Dec). So is anything
        tonight (24 Dec, the audit: "movie tonight 8:00" was at 8 that morning, over as it was added)."""
        if "start_local" not in self.fields:
            return
        start = datetime.fromisoformat(self.fields["start_local"])
        minute = start.hour * 60 + start.minute
        dinner = DINNER.search(" ".join(self.tokens[i].text for i in self.title_at)) and minute < 12 * 60
        if (dinner or self.event_word == "tonight") and self.is_evening(minute):
            self.later_by(timedelta(hours=12))

    def is_evening(self, minute: int) -> bool:
        """Whether this minute was typed with no am or pm, and is 12 hours later in the evening: 8:00 is 8pm, and 12:30
        and 1:30 are after midnight. From 4:00 to 6:59 it was read as the evening's already."""
        if not 7 * 60 <= minute < 16 * 60:
            return False
        typed = [(i, word.rpartition("@")[2]) for i, word in enumerate(self.words)]
        return any(MORNING_OR_NOT.match(w) and time_start(w) == minute and self.typed_bare(i, w) for i, w in typed)

    def breakfast_in_the_morning(self) -> None:
        """Breakfast at 6:30, with no am or pm, is the morning's, where 6:30 is else the evening's (24 Dec, the audit:
        "breakfast tomorrow 6:30" was at 6:30pm)."""
        start = self.fields.get("start_local")
        if start is None or not BREAKFAST.search(" ".join(self.tokens[i].text for i in self.title_at)):
            return
        for i, word in enumerate(self.words):
            typed = SIX_IN_THE_EVENING.match(word.rpartition("@")[2])
            if typed and f"{int(typed[1]) + 12}:{typed[2]}" == start[11:] and i not in self.title_at:
                self.later_by(-timedelta(hours=12))
                return

    def midnight_ends_its_day(self) -> None:
        """An event at midnight starts as its day ends, at 12am, not a minute before (24 Dec, the audit: "party at
        midnight" was 11:59pm to 12:59am); a due at midnight is still that day's last minute."""
        if "rrule" in self.fields or self.fields.get("start_local", "")[11:] != "23:59":
            return
        if any(self.typed_bare(i, "midnight") and i not in self.title_at for i in range(len(self.words))):
            self.later_by(timedelta(minutes=1))

    def later_by(self, by: timedelta) -> None:
        for side in ("start_local", "end_local"):
            self.fields[side] = format_local(datetime.fromisoformat(self.fields[side]) + by)

    def next_time_it_comes(self) -> None:
        """A weekday whose time is over today is next week's ("call mom wed 2pm", said that Wednesday at 3), and a
        repeat's due already gone today starts tomorrow (the audit, 23 Dec: both were in the past as they were
        added). So is "the 23rd" next month's. A time alone, or "today", stays: it may be what you did."""
        said_once = self.timed and "rrule" not in self.fields
        if said_once and datetime.fromisoformat(self.fields["end_local"]) <= self.now:
            again = comes_again(self.event_word, datetime.fromisoformat(self.fields["start_local"]).date())
            if again:
                self.move_to(again)
        if "rrule" in self.fields and not self.timed and self.due_day is None and self.due_minute is not None:
            release = self.fields.get("release_local")
            day = datetime.fromisoformat(release).date() if release else self.today
            due = on_clock(day + timedelta(days=self.due_minute < self.day_start), self.due_minute)
            if due < self.now and not release:
                day, due = day + timedelta(days=1), due + timedelta(days=1)
            self.first_day, self.fields["due_local"] = day, format_local(due)

    def settle_lone_words(self) -> None:
        """`thesis notes split`, `laundry background ~2h`: a word that is also plain English is a setting only at the
        end or beside another one. Before a word of the title it's the title's: "split bill with Sam", "background
        check form" (the audit, 23 Dec: both lost it)."""
        for i in sorted(self.lone, reverse=True):
            if i + 1 not in self.title_at and len(self.title_at) > 1:
                self.title_at.remove(i)
                name, value = self.lone[i]
                self.mark(i, 1, name, value)

    def last_its_length(self) -> None:
        """`2h meeting tomorrow 3pm`, `meeting 3pm with Sam for 30 minutes`: with no end typed, a length longer than the
        hour assumed, or said with "for", is how long the event is (24 Dec, the audit: the first was two hours of work
        to fit between 3 and 4). A shorter one fits in that hour (`run 7am ~30m`)."""
        if NO_LENGTH not in self.result.warnings or "start_local" not in self.fields:
            return
        given, elastic = self.fields.get("length_min"), self.fields.get("elastic_min")
        length = elastic[1] if elastic else given
        if not length or (length <= DEFAULT_FIXED_LENGTH_MIN and not (given and self.for_so_long)):
            return
        try:
            end = datetime.fromisoformat(self.fields["start_local"]) + timedelta(minutes=length)
        except OverflowError:  # past the year 9999: as it was
            return
        self.fields["end_local"] = format_local(end)
        if given:
            self.result.warnings.remove(NO_LENGTH)
            self.timed_length = self.fields.pop("length_min")

    def range_as_window(self) -> bool:
        """`lunch every day 11:30am-2pm 30-45m`: a range with its own length, or a flexible kind's range, is when it
        may happen, not a fixed sitting that long."""
        if "start_local" not in self.fields:
            return False
        self.fields["release_local"] = self.fields.pop("start_local")
        self.fields["due_local"], self.due_day = self.fields.pop("end_local"), None  # in a due's place, its day's too
        # the hour assumed was the window's, not the work's: say so (24 Nov: "run 7am ~30m" warned "no length given")
        if NO_LENGTH in self.result.warnings:
            until = datetime.fromisoformat(self.fields["due_local"])
            self.result.warnings[self.result.warnings.index(NO_LENGTH)] = (
                f"no end time given: until {clock_time(until)} assumed"
            )
        # `groceries /errand at 10am 45m`: the 45 minutes is the errand's length, not only its window's (it took the
        # kind's hour instead, which didn't fit the window, 27 Oct).
        if self.timed_length is not None and "length_min" not in self.fields and "elastic_min" not in self.fields:
            self.fields["length_min"] = self.timed_length
        return True

    def inferred_preset(self) -> str:
        if self.fields.get("amount") == "open":
            return "Side project"
        if MEAL.search(self.fields["title"]) and not SOCIAL.search(self.fields["title"]):
            return "Routine"
        if "start_local" in self.fields:
            return "Class" if "rrule" in self.fields and CLASSLIKE.search(self.fields["title"]) else "Event"
        if self.fields.get("certainty") == "tentative":
            return "Maybe"
        # What the title says it is, when you have that kind (audit, 8 Nov: "quiz prep 2h due tue" was an Assignment,
        # so planned after the quiz; the same title added as fields was Exam prep).
        if self.presets and (said := guess_preset(self.fields["title"], self.presets)):
            return said
        due = "due_local" in self.fields and not self.bare_day
        if due and "rrule" in self.fields and guess_preset(self.fields["title"], SCHOOLWORK) is None:
            return "Errand"  # "groceries every week due sunday"; "problem set every week due fri" is schoolwork
        kinds = set(self.presets) or SCHOOLWORK | {"Errand"}
        return fallback_kind(self.fields["title"], due, kinds, year=self.now.year, tags=self.areas)  # C97

    def with_bare_hours(self) -> list[Token]:
        """The words with two bare numbers said as the hours they are, "1:00-4:00" for "1-4"; none when they aren't
        (24 Dec, the user's answer: "Lab every Thursday 1-4" is 1 to 4pm; it was a to-do called "lab 1-4").

        They're the hours of a line that says its day and no time, as long as they count nothing. On a repeat that says
        its days they may stand anywhere ("lab 1-4 every thursday"); with one day, right after it ("study fri 2-5") or
        said as times before it ("meeting from 2 to 4 tomorrow"), since "problems 1-4 thu" and "lab 1-2 fri" are what's
        done that day."""
        due = "due_local" in self.fields and not self.bare_day
        released = "release_local" in self.fields and not DASHED.match(self.release_word)
        if self.timed or self.no_day or self.due_minute is not None:
            return []
        if not self.week_days and (due or released):
            return []  # "essay due fri 2-5": it says what the day is for
        for i in range(len(self.tokens)):
            used, hours = self.bare_hours(i)
            if used:
                first, last = self.tokens[i], self.tokens[i + used - 1]
                words = " ".join(t.text for t in self.tokens[i : i + used])
                return [*self.tokens[:i], Token(words, first.start, last.end, hours), *self.tokens[i + used :]]
        return []

    def bare_hours(self, i: int) -> tuple[int, str]:
        """How many words from words[i] on are the day's hours with no am or pm ("1-4", "1 to 4"), and the range they
        are; (0, "") for none."""
        used, said = two_numbers(self.words[i : i + 4])
        mine = [n for n in range(i, i + used) if n in self.title_at or self.is_taken_for_a_day(n)]
        if not used or len(mine) < used or not set(self.title_at) - set(mine):
            return 0, ""
        after_a_day = self.is_after_a_day(i)
        as_times = self.words[i] == "between" or (i > 0 and self.words[i - 1] in ("from", "at"))
        on = self.words[i + used : i + used + 1] == ["on"]
        before_a_day = timetable(self.words, i + used)[0] or (as_times and self.is_a_said_day(i + used + on))
        if not (after_a_day or before_a_day or self.repeats_on_its_days()):
            return 0, ""
        if self.counts_things(i, used, after_a_day):
            return 0, ""
        hours = self.on_the_clock(said)
        return (used, hours) if hours else (0, "")

    def is_taken_for_a_day(self, i: int) -> bool:
        """Whether words[i] is two numbers read as a day so far: "yoga every day 1-2" was due January 2, and "lab every
        thursday from 1-4" began January 4."""
        released = i > 0 and self.words[i - 1] == "from" and self.release_word == self.words[i]
        return bool(DASHED.match(self.words[i])) and (released or (self.bare_day and self.due_word == self.words[i]))

    def repeats_on_its_days(self) -> bool:
        """Whether the line repeats on days it says: "every thursday", "daily", "mon-fri"; not "every week"."""
        rule = self.fields.get("rrule", "")
        daily = rule_parts(rule).get("FREQ") == "DAILY" and "INTERVAL" not in rule_parts(rule)
        # `format_line` writes a repeat as its rule, and then its times in full: a title's own "1-4" is no time
        written = any(word.startswith("rrule:") for word in self.words)
        return (names_days(rule) or daily) and not written

    def is_after_a_day(self, i: int) -> bool:
        """Whether words[i] comes right after a day or a repeat's days, or their "from", "at" or "night"."""
        j = i - 1
        while j > 0 and self.words[j] in {"from", "at", *PART_OF_DAY}:
            j -= 1
        if j < 0:
            return False
        return any(timetable(self.words, k)[1] == j + 1 - k for k in range(j + 1)) or self.is_a_said_day(j)

    def is_a_said_day(self, i: int) -> bool:
        """Whether words[i] is part of a day the line says it's on, or of the days it repeats on."""
        if i >= len(self.tokens):
            return False
        if self.bare_day and DASHED.match(self.due_word) and (day := read_date(self.days, i, self.today)):
            return says_one_day(self.words[i : i + day[1]])  # "meeting at 2-4 fri" was due February 4
        kinds = {"window", "due_local"} | ({"repeat", "rrule", "on"} if self.repeats_on_its_days() else set())
        for span in self.result.spans:
            if span.kind in kinds and span.start <= self.tokens[i].start < span.end:
                said = [t.word for t in self.tokens if span.start <= t.start < span.end]
                return span.kind != "due_local" or says_one_day(said)
        return False

    def counts_things(self, i: int, used: int, after_a_day: bool) -> bool:
        """Whether two numbers say which ones or how many: after what they number ("ch 1-4", "sets 3-5"), or before what
        they count ("2-3 pages", "4-6 people"; any word of the title, unless a day came just before them)."""
        j = i - 1
        while j > 0 and self.words[j] in ("from", "at"):
            j -= 1
        before = self.words[j].rstrip(".") if j >= 0 else ""
        # one lab or lecture is a class, so on its days they're its hours; "watch lecture 1-4" isn't
        its_hours = before in ("lab", "lecture") and not WORKED_THROUGH & set(self.words[:j])
        if before in SERIES and not its_hours:
            return True
        after = self.words[i + used : i + used + 2]
        if not after or self.tokens[i + used - 1].text[-1] in ",;.":
            return False
        if after[0] in THINGS | {"of"} or (after[0] in DESCRIBED and after[-1] in THINGS):
            return True
        return self.is_plural(i + used) or (not after_a_day and self.is_title_word(i + used))

    def on_the_clock(self, said: str) -> str:
        """Two bare numbers as the range they'd be with their minutes ("1:00-4:00": 1 to 6 is the afternoon), or in the
        part of the day the line names ("trivia every tue night 8-10"); "" when that's no range."""
        low, _, high = said.partition("-")
        if CLOCK.get() == "12h" and max(int(low), int(high)) > 12:
            return ""
        hours, words = f"{low}:00-{high}:00", set(self.words)
        if words & (IN_THE_MORNING | AT_NIGHT) and max(int(low), int(high)) <= 12:
            hours = f"{low}{'pm' if words & AT_NIGHT else 'am'}-{high}"
            if not (5 if words & AT_NIGHT else 4) <= int(low) <= 11:
                return ""
        return hours if parse_time_range(hours) else ""

    def with_work_due(self) -> list[Token]:
        """The words with "due" before their day and time, when what they say is long work; none when it isn't (24 Dec,
        the user's answer: "essay 10h Mon 3pm" is ten hours of work due then; it was an event from 3pm to 1am).

        Work is what Friday would guess is an assignment, a project, reading or getting ready for an exam (or a kind you
        typed that is one), and not something you go to. It's long when it's more than one sitting; of six hours or
        more, it's work with no word for its kind too, but for what you spend a day at (`A_DAY_AT`). With "for", an end
        of its own, or anything else, the length is the event's."""
        as_an_event = self.for_so_long or self.ends_as_said or self.week_days or not self.timed
        if as_an_event or self.length_said <= ONE_SITTING_MIN or not self.is_work():
            return []
        at = {t.start: n for n, t in enumerate(self.tokens)}
        days = {at[s.start] for s in self.result.spans if s.kind in ("at", "on", "due_local")}
        days -= {n + 1 for n in days if self.words[n] == "on"}  # "on mon 3pm" is one day, not two
        length, used = self.length_at or (-1, 0)
        out: list[Token] = []
        for i, token in enumerate(self.tokens):
            if i in days:
                out.append(Token("", token.start, token.start, "due"))
            if i == length:  # "15:00 10 hours": a length wherever it's said
                out.append(Token(token.text, token.start, self.tokens[i + used - 1].end, f"~{self.length_said}m"))
            elif not length < i < length + used:
                out.append(token)
        return out

    def is_work(self) -> bool:
        """Whether the title, or the kind typed, says work to do rather than something at a time."""
        if any(s.kind == "preset" for s in self.result.spans):
            return self.fields["preset"] in SCHOOLWORK
        title = self.fields["title"]
        kind = guess_preset(title, SCHOOLWORK) or ("Assignment" if HANDED_IN.search(title) else None)
        words = [w for w in BEFORE_WHAT_IT_IS_FOR.split(title.lower())[0].split() if w.isalpha()]
        if kind is None:
            known = {*re.findall(r"[a-z]+", title.lower())} & A_DAY_AT or category_of(title, EVENT_WORDS)
            return self.length_said >= NO_KIND_WORK_MIN and not known
        if words and (words[-1] in GONE_TO or words[0] in ("go", "attend")):
            return False
        return kind != "Exam prep" or bool(GETTING_READY.search(title))

    def is_work_due(self, title: str) -> bool:
        """Whether the line reads as work with a length, this title and a due it can be done by."""
        sized = "duration_units" in self.fields or "min_units" in self.fields
        in_time = self.fields.get("release_local", "") < self.fields.get("due_local", "")
        return sized and in_time and not self.timed and self.fields["title"] == title

    def set_amount(self) -> None:
        length = self.fields.pop("length_min", None)
        elastic = self.fields.pop("elastic_min", None)
        if "start_local" in self.fields:
            return  # a fixed item is exact to the minute and already has its end
        if length is not None:
            self.fields["duration_units"] = units(length)
        if elastic is not None:
            low, high = units(elastic[0]), units(elastic[1])
            self.fields |= {"amount": "elastic", "min_units": low, "ideal_units": high, "max_units": high}

    def start_on_its_day(self) -> None:
        """A repeat on certain weekdays begins on the first of them: "piano mondays 4pm" said on a Sunday starts
        Monday, not that Sunday, and "every other thursday" counts its weeks from this Thursday, not the next. One on
        a day of the month begins on it."""
        rule = self.fields.get("rrule", "")
        if rule.startswith("FREQ=MONTHLY;BY") and "start_local" in self.fields:
            begins = datetime.fromisoformat(self.fields["start_local"])
            first = next_occurrence(rule, begins, begins - timedelta(minutes=1))
            return self.move_to(first.date()) if first else None
        if rule and "start_local" not in self.fields:
            return self.count_from_its_day(rule)
        days = re.search(r"BYDAY=([A-Z,]+)", rule)
        if not days or "start_local" not in self.fields:
            return
        wanted = {RRULE_DAYS.index(d) for d in days[1].split(",") if d in RRULE_DAYS}
        start = datetime.fromisoformat(self.fields["start_local"]).date()
        ahead = next((n for n in range(7) if (start + timedelta(days=n)).weekday() in wanted), 0)
        if ahead:
            self.move_to(start + timedelta(days=ahead))

    def count_from_its_day(self, rule: str) -> None:
        """The first day of a to-do that repeats, its due and its window counted from there. A due with a day of its own
        says which it is (`day_due_on`); "every other tuesday" begins this Tuesday, not the next (24 Dec, the audit: a
        to-do skipped its first)."""
        due, release = self.fields.get("due_local"), self.fields.get("release_local")
        parts = rule_parts(rule)
        begins = self.series_start_date().date()
        if due and self.due_day is not None:
            due_at = datetime.fromisoformat(due)
            if release and release > due:
                return
            if names_days(rule):
                self.first_day = day_due_on(on_last_days(rule), (due_at - timedelta(minutes=self.day_start)).date())
            elif parts["FREQ"] in ("MONTHLY", "YEARLY"):
                # "rent every month due the 1st": a fixed count of days from another day of the month isn't the 1st's
                self.first_day = due_at.date()
                if self.first_day > begins and not release:  # each opens as long before its due as the first
                    self.fields["release_local"] = format_local(on_clock(begins, self.day_start))
                if parts["FREQ"] == "MONTHLY" and (due_at.day == 31 or self.due_word == "eom"):
                    self.fields["rrule"] = rule.replace("FREQ=MONTHLY", "FREQ=MONTHLY;BYMONTHDAY=-1")
        elif names_days(rule) and int(parts.get("INTERVAL", "1")) > 1:
            first = next(iter(rule_days(on_last_days(rule), begins, begins + timedelta(days=400))), begins)
            self.first_day = first
            for name, at in (("release_local", release), ("due_local", due)):
                if at:
                    self.fields[name] = format_local(datetime.fromisoformat(at) + (first - begins))

    def series_start_date(self) -> datetime:
        release = self.fields.get("release_local")
        return local_midnight(self.first_day or (datetime.fromisoformat(release).date() if release else self.today))


def minutes_said(words: list[str], i: int) -> tuple[int, int] | None:
    """The minutes "2 hours", "90 min", "half an hour", "1 hour 30 min" or "an hour and a half" say at words[i], and the
    words used. Not "5 m", which may be meters."""
    words = [*words[i : i + 8], *[""] * 8]
    if words[0] == "half":
        at = 1 + (words[1] in ("a", "an"))
        return (30, at + 1) if words[at] in ("hour", "hr") else None
    if words[1:4] == ["and", "a", "half"]:  # "one and a half hours"
        words, extra = [words[0], *words[4:]], 3
    else:
        extra = 0
    first = read_ahead(words[:2])
    if not first or first[1] not in "hm" or words[first[2] - 1] == "m" or not first[0]:
        return None
    minutes, used = (first[0] + (0.5 if extra else 0)) * (60 if first[1] == "h" else 1), first[2]
    if first[1] == "h" and not extra:
        at = used + (words[used] == "and")
        more = read_ahead(words[at : at + 2]) if words[at][:1].isdecimal() else None
        if words[used : used + 3] == ["and", "a", "half"]:
            minutes, used = minutes + 30, used + 3
        elif more and more[1] == "m" and words[at + more[2] - 1] != "m":
            minutes, used = minutes + more[0], at + more[2]
    return (round(minutes), used + extra) if 1 <= minutes < 60 * 1000 else None


def comes_again(word: str, day: date) -> date | None:
    """The day the same word says after this one: a week on for a weekday, the next month's for "5th"."""
    if word in WEEKDAY_NAMES:
        return day + timedelta(days=7)
    number = nth(word)
    return next_numbered(day + timedelta(days=1), number) if number else None


def on_clock(day: date, minute: int) -> datetime:
    return local_midnight(day) + timedelta(minutes=minute)


def named(word: str) -> bool:
    """Whether a word has a letter in it: "#3" and "+1" are numbers, not names."""
    return any(c.isalpha() for c in word)


def units(minutes: int) -> int:
    return math.ceil(minutes / UNIT_MIN)


def time_range(fields: dict[str, Any], first: str, last: str) -> str:
    """`at 2026-10-24 15:00-15:45`; when a range can't say it, an event's has `for 45m`, and a window's is ""."""
    if first not in fields or last not in fields:
        return ""
    start, end = datetime.fromisoformat(fields[first]), datetime.fromisoformat(fields[last])
    minute, length = start.hour * 60 + start.minute, (end - start) // timedelta(minutes=1)
    if parse_time_range(said := f"{start:%H:%M}-{end:%H:%M}") == (minute, minute + length):
        return f"at {start:%Y-%m-%d} {said}"
    return f"at {start:%Y-%m-%d %H:%M} for {length}m" if first == "start_local" else ""


def format_line(fields: dict[str, Any]) -> str:
    """A quick-add line that parses back to the same fields. Its own time comes first: one left in the title, "flight
    sat 5pm", is a second time there too."""
    parts = [time_range(fields, "start_local", "end_local")] if "start_local" in fields else []
    sized = "duration_units" in fields or "min_units" in fields  # a range with a length of its own is a window
    flexible = sized or fields.get("preset") in FLEXIBLE_KINDS
    window = time_range(fields, "release_local", "due_local") if flexible else ""
    parts += [window, fields.get("title", "")]
    if "area" in fields:
        parts.append("#" + fields["area"].replace(" ", ""))
    parts += [f"+{tag}" for tag in fields.get("tags", [])]
    if "preset" in fields:
        parts.append("/" + fields["preset"].lower().replace(" ", "-"))
    if "release_local" in fields and not window:
        parts.append(f"from {datetime.fromisoformat(fields['release_local']):%Y-%m-%d %H:%M}")
    if "due_local" in fields and not window:
        parts.append(f"due {datetime.fromisoformat(fields['due_local']):%Y-%m-%d %H:%M}")
    if fields.get("amount") == "elastic":
        parts.append(f"~{fields['min_units'] * UNIT_MIN}m-{fields['max_units'] * UNIT_MIN}m")
    elif "duration_units" in fields:
        parts.append(f"~{fields['duration_units'] * UNIT_MIN}m")
    if "rrule" in fields:
        parts.append(f"every rrule:{fields['rrule']}")
        if "per_window" in fields:
            parts.append(f"{fields['per_window']}x")
    if "importance" in fields:
        parts.append(f"!{fields['importance']}")
    if "energy" in fields:
        parts.append(f"@{fields['energy']}")
    if fields.get("certainty") == "tentative":
        parts.append("maybe")
    if fields.get("background"):
        parts.append("runs by itself")
    if "shape" in fields:
        parts.append(fields["shape"].replace("_", "-"))
    for kind in ("after", "before"):
        parts += [f"{kind}:T{ref}" if isinstance(ref, int) else f'{kind}:"{ref}"' for ref in fields.get(kind, [])]
    if fields.get("amount") == "open":
        parts.append("open")  # read only as the last word
    return " ".join(p for p in parts if p)
