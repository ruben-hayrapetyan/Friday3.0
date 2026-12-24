"""Date, time and duration shorthand (DESIGN §9.4), read from lists of lowercase words; and dates written for you."""

import calendar
import re
from datetime import date, datetime, timedelta

from friday.core.time import WEEKDAYS, clock_time

WEEKDAY_NAMES = (
    {name: i for i, name in enumerate(WEEKDAYS)}
    | {name.lower(): i for i, name in enumerate(calendar.day_name)}
    | {"tues": 1, "weds": 2, "thur": 3, "thurs": 3}
)
TOMORROW = {"tomorrow", "tmrw", "tmr", "tmw"}
TIME_WORDS = {"noon": 12 * 60, "midnight": 23 * 60 + 59}  # midnight as a due is the end of that day
MONTH_NAMES = (
    {name.lower(): i for i, name in enumerate(calendar.month_abbr) if name}
    | {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
    | {"sept": 9}
)

DURATION = re.compile(r"^(?:(\d+(?:\.\d+)?)h)?(?:(\d+)m)?$")
TIME_24H = re.compile(r"^(\d{1,2}):(\d{2})$")
TIME_12H = re.compile(r"^(\d{1,2})(?::(\d{2}))?(am|pm)$")
OFFSET_DAYS = re.compile(r"^\+?(\d+)d$")
# "in 3 days", "in a week", "in 2 hours": the words the due picker reads (web todo/Pickers.tsx readRelative), and
# counts in words up to twelve (4 Dec: only "in 3d" was read; "due in 3 days" stayed in the title)
COUNT_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
COUNT_WORDS |= {"seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
UNITS_AHEAD = dict.fromkeys(("m", "min", "mins", "minute", "minutes"), "m")
UNITS_AHEAD |= dict.fromkeys(("h", "hr", "hrs", "hour", "hours"), "h")
UNITS_AHEAD |= dict.fromkeys(("d", "day", "days"), "d") | dict.fromkeys(("w", "wk", "wks", "week", "weeks"), "w")
JOINED_AHEAD = re.compile(r"^(\d+(?:\.\d+)?)([a-z]+)$")  # 3d, 2wks, 1.5h
MONTH_DAY = re.compile(r"^(\d{1,2})-(\d{1,2})$")
SLASH_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})(?:/(\d{2}|\d{4}))?$")  # 10/30, 10/30/26
ONE_END = r"(noon|midnight|\d{1,2}(?::\d{2})?(?:am|pm)?)"
BARE_TIME = re.compile(r"^([1-9]|1[0-2])(?::([0-5]\d))?$")  # 1, 12, 1:30: which half of the day isn't said
TIME_RANGE = re.compile(rf"^{ONE_END}-{ONE_END}$")  # 3-4pm, 10:10-11:25, noon-1pm
DAY_NUMBER = re.compile(r"^(\d{1,2})(?:st|nd|rd|th)?$")  # 5, 5th
DASHES = re.compile("[–—]")  # Friday's own dash, "3–4pm"
AM_PM = re.compile(r"^([\d:-]*[ap])\.m\.?$")  # p.m., 3p.m., 3-4p.m
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
A_MONTH, NTH = "|".join(MONTH_NAMES), r"\d{1,2}(?:st|nd|rd|th)"
# "jan 5", "jan the 5th 2028", "the 5th", "5th of jan", "the 5th of the month"
NUMBERED_DAY = re.compile(
    rf"(?:(?P<month>{A_MONTH}) (?:the )?(?P<day>\d{{1,2}})(?:st|nd|rd|th)?"
    rf"|(?:the )?(?P<nth>{NTH})(?: (?:of )?(?P<of>{A_MONTH})| of (?:the |this |next )?month)?)(?P<year> 20\d\d)?(?!\S)"
)
# "8 jan", "8 jan 2028" (24 Dec, the audit: "exam 8 jan 3pm" was today at 3pm); "ch 8 jan 3" is the 3rd
DAY_THEN_MONTH = re.compile(
    rf"(?P<nth>\d{{1,2}}) (?P<of>{A_MONTH})(?P<year> 20\d\d)?(?!\S)(?! (?:the )?\d{{1,2}}(?:st|nd|rd|th)?(?!\S))"
)
ALSO_WORDS = ("may", "march")  # "8 may come to dinner": a day only where something says so
SAYS_A_DAY = frozenset("on due by from until till".split())

# Days named somewhere in a sentence (names_the_day)
_MONTH = rf"\b({'|'.join(sorted(MONTH_NAMES, key=len, reverse=True))})\b\.?"
_CLOCK = r"\d{1,2}(?::\d{2})?\s*(?:[ap]\.?m\b\.?)"
CLOCK_TIMES = re.compile(
    rf"\d{{1,2}}(?::\d{{2}})?\s*-\s*{_CLOCK}|{_CLOCK}|\d{{1,2}}:\d{{2}}(?::\d{{2}})?|\bat\s+\d{{1,2}}\b(?!\s*/)"
)
ORDINAL = re.compile(r"(\d)(?:st|nd|rd|th)\b")
YEAR_FIRST = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})(?=\b|t)")
SLASHED = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?\b")
# "Chapters 3/4", "problems 1/2, 3/4", "1/2 page": numbers of things, not days (24 Dec, the audit: "Chapters 3/4 due
# Friday" was no word for that Friday)
_PAIR = r"\d{1,2}/\d{1,2}\b"
PAIRS_OF_THINGS = re.compile(
    r"\b(?:chapters?|ch|sections?|sec|problems?|exercises?|pages?|pp|parts?|labs?|units?)\b\.?\s*"
    rf"{_PAIR}(?:\s*(?:,|and|&)\s*{_PAIR})*|\b{_PAIR}\s+pages?\b"
)
MONTH_FIRST = re.compile(
    rf"{_MONTH}\s+(\d{{1,2}}\b(?:\s*(?:-|,|and|&|to|through)\s*\d{{1,2}}\b)*)(?:,?\s*(\d{{4}})\b)?"
)
DAY_FIRST = re.compile(rf"\b(\d{{1,2}})\s+(?:of\s+)?{_MONTH}(?!\s+\d{{1,2}}\b)(?:,?\s*(\d{{4}})\b)?")


# Dates written for you are in US order, every sentence through these (13 Dec, the user chose "Thursday, Nov 12").
def month_day(day: date) -> str:
    """ "Nov 12"."""
    return f"{day:%b} {day.day}"


def day_words(day: date) -> str:
    """ "Thu, Nov 12"."""
    return f"{day:%a}, {month_day(day)}"


def moment_words(moment: datetime) -> str:
    """A day and its time on your clock: "Fri, Nov 6, 5pm"."""
    return f"{day_words(moment)}, {clock_time(moment)}"


def word_said(text: str) -> str:
    """A typed word as the readers here take it: lowercase, with a plain dash, without the comma or full stop after it
    or the dots in "p.m."."""
    word = DASHES.sub("-", text.lower())
    word = word.rstrip(",.;!") or word
    return AM_PM.sub(r"\1m", word)


def parse_duration(text: str) -> int | None:
    """Minutes in `30m`, `1.5h` or `1h30m`."""
    match = DURATION.match(text)
    if not match or not any(match.groups()):
        return None
    hours, minutes = match.groups()
    total = float(hours or 0) * 60 + int(minutes or 0)
    return round(total) if total > 0 else None


def parse_time(text: str) -> int | None:
    """Minutes after midnight in `15:00`, `3pm`, `9:30am` or `noon`."""
    if text in TIME_WORDS:
        return TIME_WORDS[text]
    if match := TIME_24H.match(text):
        hour, minute = int(match[1]), int(match[2])
        if len(match[1]) == 1 and 1 <= hour <= 6:
            hour += 12  # "6:15" without am or pm is the evening, as people write it; "06:15" stays the morning
    elif match := TIME_12H.match(text):
        hour, minute = int(match[1]) % 12 + (12 if match[3] == "pm" else 0), int(match[2] or 0)
        if int(match[1]) > 12:
            return None
    else:
        return None
    return hour * 60 + minute if hour < 24 and minute < 60 else None


def parse_time_range(text: str) -> tuple[int, int] | None:
    """Start and end minutes in `3-4pm` (the start takes the end's am or pm), `7:30pm-9pm` or `10:10-11:25`. One that
    goes on after midnight ends past 1440: 10pm-1am, 22:00-06:00, 10-2am (23 Dec, the audit: "party 10pm-1am" was a
    to-do due that night); only when that's plain, so 5pm-3pm isn't 22 hours. An end that's only an hour is the first
    such one after the start: 9am-5, 10:30-12, noon-1 (24 Dec, the audit: "work fri 9am-5" was a to-do due that day).
    From a start that says it's pm, that may be after midnight: 10pm-1, 8pm-12, 10pm-1:30 (24 Dec, the user's answer:
    "party fri 10pm-1" is 10pm to 1am). Any other start doesn't say so much: 6:30-5 is no range."""
    match = TIME_RANGE.match(text)
    if not match:
        return None
    first, last = match.groups()
    if last.isdecimal() and 1 <= int(last) <= 12 and not first.isdecimal():
        start = 0 if first == "midnight" else parse_time(first)
        if start is None:
            return None
        end = first_such(last, start)
        return (start, end) if end < 24 * 60 or says_pm(first) else None
    suffix = {"noon": "am", "midnight": "pm"}.get(last) or (last[-2:] if last.endswith(("am", "pm")) else "")
    said = first.endswith(("am", "pm")) or first in TIME_WORDS  # which half of the day the start is in
    if first.isdecimal() and ":" in last and not suffix:
        first += ":00"  # 3-4:30 is 3:00-4:30
    start = 0 if first == "midnight" else parse_time(first if said or not suffix else first + suffix)
    end = 24 * 60 if last == "midnight" else parse_time(last)
    if start is None or end is None:
        return None
    if start >= end and suffix == "pm" and not said:
        start -= 12 * 60  # 11-1pm is 11am to 1pm
    if start >= end and not suffix and end < 12 * 60:
        end += 12 * 60  # 6:15-7:30 is 6:15pm to 7:30pm: the end follows the start
    if start >= end and suffix == "am" and last != "noon":
        if not said and start > end:
            start += 12 * 60  # 10-2am is 10pm to 2am
        if start >= 12 * 60:
            end += 24 * 60
    if start >= end and not suffix and ":" in first and int(first.split(":")[0]) > 12:
        hour, _, minute = last.partition(":")  # 22:00-6:00: on a 24-hour clock, as its start is
        if int(hour) < 12:
            end = (int(hour) + 24) * 60 + int(minute or 0)
    if start >= end and first.endswith("pm") and BARE_TIME.match(last):
        end = first_such(last, start)  # 10pm-1:30; "13:30-12:00" is on a 24-hour clock, and ends before it starts
    return (start, end) if start < end else None


def says_pm(text: str) -> bool:
    """Whether a time says it's after noon: 10pm, 22:00; not 6:30, which is only read so."""
    return text.endswith("pm") or (":" in text and int(text.split(":")[0]) > 12)


def first_such(text: str, start: int) -> int:
    """The first time after `start` that a clock shows this (1, 1:30), within twelve hours."""
    hour, _, minute = text.partition(":")
    return start + ((int(hour) * 60 + int(minute or 0) - start) % (12 * 60) or 12 * 60)


def time_start(text: str) -> int | None:
    """A time, or the start of a time range."""
    found = parse_time(text)
    if found is None and (span := parse_time_range(text)):
        return span[0]
    return found


def names_the_day(words: str, day: date) -> bool | None:
    """Whether a sentence names this day: by its date (any it lists: "Oct 2, 9 and 16", "Oct 1-3"), and by its weekday
    when it says one. None when it names none ("due in week 3", "tomorrow"). Times are left out first, so "Oct 12 at
    2pm" doesn't name the 2nd."""
    said = ORDINAL.sub(r"\1", re.sub(r"[‐-―]", "-", words.lower()))
    said = CLOCK_TIMES.sub(" ", said)
    dates: set[tuple[int | None, int, int]] = {(int(y), int(m), int(d)) for y, m, d in YEAR_FIRST.findall(said)}
    said = PAIRS_OF_THINGS.sub(" ", YEAR_FIRST.sub(" ", said))
    for a, b, y in SLASHED.findall(said):
        year = int(y) + (2000 if len(y) == 2 else 0) if y else None
        dates |= {(year, int(a), int(b)), (year, int(b), int(a))}  # 10/2, or 2/10 where the day comes first
    for month, days, y in MONTH_FIRST.findall(said):
        dates |= {(int(y) if y else None, MONTH_NAMES[month], d) for d in days_listed(days)}
    for d, month, y in DAY_FIRST.findall(said):
        dates.add((int(y) if y else None, MONTH_NAMES[month], int(d)))
    weekdays = {
        WEEKDAY_NAMES[name] for word in re.findall(r"[a-z]+", said) for name in (word, word[:-1])
        if name in WEEKDAY_NAMES and (name == word or word.endswith("s"))
    }  # fmt: skip
    if not dates and not weekdays:
        return None
    dated = not dates or any((y in (None, day.year)) and (m, d) == (day.month, day.day) for y, m, d in dates)
    return dated and (not weekdays or day.weekday() in weekdays)


def days_listed(listed: str) -> set[int]:
    """The days of "2, 9 and 16", or of "2-4"."""
    out: set[int] = set()
    for part in re.split(r",|and|&", listed):
        ends = [int(n) for n in re.findall(r"\d+", part)]
        out |= set(range(ends[0], ends[-1] + 1)) if ends else set()
    return out


def next_weekday(today: date, weekday: int) -> date:
    return today + timedelta(days=(weekday - today.weekday()) % 7)


def next_numbered(today: date, day: int, month: int | None = None, weekday: int | None = None) -> date | None:
    """The next such day of `month`, or of any month, this one's if it's still ahead; on `weekday` when that's said
    too. One without that day is passed over: the next Feb 29 may be years away (23 Dec, the audit: "party feb 29 7pm"
    was today). None when there is none (`oct 32`)."""
    for ahead in range(8 * 12 + 1):  # eight years: 2100 has no Feb 29
        year, at = divmod(today.year * 12 + today.month - 1 + ahead, 12)
        try:
            found = date(year, at + 1, day)
        except (ValueError, OverflowError):
            continue
        if found >= today and month in (None, at + 1):
            if weekday in (None, found.weekday()):
                return found
            if month:  # "thu jan 8", a Friday: no other year's is meant
                return None
    return None


def read_date(words: list[str], i: int, today: date) -> tuple[date, int] | None:
    """The date starting at words[i] and how many words it used."""
    found = read_day(words, i, today)
    return (found[0], found[1]) if found and found[0] else None


def read_day(words: list[str], i: int, today: date) -> tuple[date | None, int] | None:
    """The day said from words[i] on, and how many words say it. The day is None when there isn't one: "feb 30",
    "thu jan 8" when that's a Friday (23 Dec, after the audit: such a day was left out, and its time made today's)."""
    word = words[i]
    following = words[i + 1] if i + 1 < len(words) else ""
    if word == "in" and (ahead := read_ahead(words[i + 1 : i + 3])) and ahead[1] in "dw" and ahead[0].is_integer():
        return days_on(today, int(ahead[0]) * (7 if ahead[1] == "w" else 1)), 1 + ahead[2]
    if word == "this" and following in WEEKDAY_NAMES:  # "due this friday" (23 Dec, the audit: "this" stayed behind)
        return next_weekday(today, WEEKDAY_NAMES[following]), 2
    next_monday = today + timedelta(days=7 - today.weekday())
    if word == "next" and following == "week":
        # "next week fri" (24 Dec, the audit: it was that Monday, with "fri" left in the title)
        at = i + 2 + (words[i + 2 : i + 3] == ["on"])
        if at < len(words) and words[at] in WEEKDAY_NAMES:
            return next_monday + timedelta(days=WEEKDAY_NAMES[words[at]]), at + 1 - i
        return next_monday, 2
    if word == "next" and following in WEEKDAY_NAMES:  # that day of next week
        return next_monday + timedelta(days=WEEKDAY_NAMES[following]), 2
    of = i + 1 + (following == "of")
    if word in WEEKDAY_NAMES and words[of : of + 2] == ["next", "week"]:  # "fri next week"
        return next_monday + timedelta(days=WEEKDAY_NAMES[word]), of + 2 - i
    if word in WEEKDAY_NAMES and (dated := read_numbered(words, i + 1, today, WEEKDAY_NAMES[word])):
        return dated[0], 1 + dated[1]  # "fri jan 8" is one day
    if dated := read_numbered(words, i, today):
        return dated
    single = parse_date_word(word, today)
    return (single, 1) if single or written_as_a_date(word) else None


def read_numbered(words: list[str], i: int, today: date, weekday: int | None = None) -> tuple[date | None, int] | None:
    """A day said by its number, as `read_day` gives it: "jan 5th", "the 5th", "the 5th of jan 2028"; and after its
    weekday also "1/8", or "1-8" with a time ("fri 2-4" alone is two to four)."""
    if i >= len(words):
        return None
    timed = i + 1 < len(words) and time_start(words[i + 1]) is not None
    dashed = timed and MONTH_DAY.match(words[i])
    if weekday is not None and (dashed or ISO_DATE.match(words[i]) or SLASH_DATE.match(words[i])):
        day = parse_date_word(words[i], today)
        return (day if day and day.weekday() == weekday else None), 1
    ahead = " ".join(words[i : i + 6])
    match = NUMBERED_DAY.match(ahead) or (day_first(words, i, weekday) and DAY_THEN_MONTH.match(ahead))
    if not match:
        return None
    said, name = match[0], match.groupdict().get("month") or match["of"]
    year = int(match["year"] or 0) if name else 0
    if match["year"] and abs(year - today.year) > 10:  # "the 5th 2000 words"
        said, year = said.removesuffix(match["year"]), 0
    used, number = said.count(" ") + 1, int(re.sub(r"\D", "", match.groupdict().get("day") or match["nth"]))
    after = words[i + used : i + used + 2]
    if number > 31 and after and after[0] != "at" and time_start(after[0]) is None:
        return None  # "march 50 miles": a count
    if year:
        day = parse_date_word(f"{MONTH_NAMES[name]}/{number}/{year}", today)
        return (day if day and weekday in (None, day.weekday()) else None), used
    if said.endswith("next month"):
        today = next_numbered(today + timedelta(days=1), 1) or today
    return next_numbered(today, number, MONTH_NAMES[name] if name else None, weekday), used


def day_first(words: list[str], i: int, weekday: int | None) -> bool:
    """Whether a plain number before a month is its day: 1 to 31, and before "may" or "march" only beside what says a
    day (its weekday, "on", a time) or at the end of the line."""
    if not words[i].isdecimal() or not 1 <= int(words[i]) <= 31 or i + 1 >= len(words):
        return False
    if words[i + 1] not in ALSO_WORDS or weekday is not None or (i > 0 and words[i - 1] in SAYS_A_DAY):
        return True
    after = words[i + 2 : i + 4]
    if after and re.fullmatch(r"20\d\d|at", after[0]):
        after = after[1:]
    timed = time_start(words[i - 1]) is not None if i else False
    return timed or not after or time_start(after[0]) is not None or after[0][:1] in ("#", "+", "~", "!", "/", "@")


def written_as_a_date(word: str) -> bool:
    """Whether a word that is no day is written as one: 2/30, 30/12, 2026-02-30, +9999999d."""
    if pair := SLASH_DATE.match(word) or MONTH_DAY.match(word):
        low, high = sorted((int(pair[1]), int(pair[2])))
        return 1 <= low <= 12 and high <= 31 and word != "24/7"
    return bool(ISO_DATE.match(word) or (word.startswith("+") and OFFSET_DAYS.match(word)))


def days_on(today: date, days: int) -> date | None:
    try:
        return today + timedelta(days=days)
    except OverflowError:  # "in 9999999 days" is past the last date there is (23 Dec, the audit: it broke the add box)
        return None


def read_ahead(words: list[str]) -> tuple[float, str, int] | None:
    """How far ahead `3 days`, `3d`, `a week`, `2 hours`, `1.5h` says: the count, its unit ("m", "h", "d" or "w")
    and the words used; None for anything else ("3 people")."""
    if words and (joined := JOINED_AHEAD.match(words[0])) and joined[2] in UNITS_AHEAD:
        count, unit, used = joined[1], joined[2], 1
    elif len(words) > 1 and words[1] in UNITS_AHEAD:
        count, unit, used = words[0], words[1], 2
    else:
        return None
    number = float(count) if re.fullmatch(r"\d+(?:\.\d+)?", count) else COUNT_WORDS.get(count)
    return None if number is None else (float(number), UNITS_AHEAD[unit], used)


def parse_date_word(word: str, today: date) -> date | None:
    if word in ("today", "tonight", "eod"):
        return today
    if word in TOMORROW:
        return today + timedelta(days=1)
    if word in WEEKDAY_NAMES:
        return next_weekday(today, WEEKDAY_NAMES[word])
    if word == "eow":
        return next_weekday(today, 6)
    if word == "eom":
        return date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])
    if word.startswith("+") and (match := OFFSET_DAYS.match(word)):
        return days_on(today, int(match[1]))
    if match := MONTH_DAY.match(word):
        return next_numbered(today, int(match[2]), int(match[1]))
    if match := SLASH_DATE.match(word):
        if match[3]:
            try:
                return date(int(match[3]) + (2000 if len(match[3]) == 2 else 0), int(match[1]), int(match[2]))
            except ValueError:
                return None
        return next_numbered(today, int(match[2]), int(match[1]))
    if ISO_DATE.match(word):
        try:
            return date.fromisoformat(word)
        except ValueError:
            return None
    return None


def read_moment(words: list[str], i: int, today: date) -> tuple[date, int | None, int] | None:
    """A date with an optional time (`fri 3pm`, `fri@3pm`, `fri 3-4pm`, `10/30 at 9am`, or a bare time meaning
    today), and words used; a time range gives its start (`parse_time_range` has the end)."""
    if "@" in words[i]:
        day_part, _, time_part = words[i].partition("@")
        day, minute = parse_date_word(day_part, today), parse_time(time_part)
        return (day, minute, 1) if day and minute is not None else None
    if (minute := time_start(words[i])) is not None:
        return today, minute, 1
    found = read_date(words, i, today)
    if not found:
        return None
    day, used = found
    if i + used < len(words) and (minute := time_start(words[i + used])) is not None:
        return day, minute, used + 1
    if (
        i + used + 1 < len(words)
        and words[i + used] == "at"
        and (minute := time_start(words[i + used + 1])) is not None
    ):
        return day, minute, used + 2  # 10/30 at 9am
    return day, None, used
