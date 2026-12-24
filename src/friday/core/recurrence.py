"""Repeats: shorthand → RRULE, RRULE → words, and expansion in local time (DESIGN §6.3)."""

import calendar
import re
from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from itertools import islice, takewhile

from dateutil.rrule import rrulestr

from friday.core.dates import DAY_NUMBER, WEEKDAY_NAMES, month_day, read_date
from friday.core.repeats import until_local

RRULE_DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
WEEKDAYS_SET = {"MO", "TU", "WE", "TH", "FR"}
EVERY_N_WEEKS = re.compile(r"^(\d+)w$")
UNITS = {"day": "DAILY", "week": "WEEKLY", "month": "MONTHLY", "year": "YEARLY"}
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "last": -1}
FULL_DAYS = {name.lower() for name in calendar.day_name}
# Days as a class timetable writes them (`timetable`): Tuesday is T or Tu, Thursday Th or R.
DAY_LETTERS = {"m": 0, "t": 1, "tu": 1, "w": 2, "th": 3, "r": 3, "f": 4}
SCHOOL_WEEK = "MO,TU,WE,TH,FR"
RUN_TOGETHER = {"mwf": "MO,WE,FR", "tth": "TU,TH", "tuth": "TU,TH", "mtwthf": SCHOOL_WEEK, "mtwrf": SCHOOL_WEEK}
BESIDE_A_TIME = {"mw": "MO,WE", "tr": "TU,TH", "m-f": SCHOOL_WEEK, "m-th": "MO,TU,WE,TH"}


def read_repeat(words: list[str], i: int, today: date) -> tuple[str, int] | None:
    """The RRULE for the shorthand starting at words[i] and how many words it used."""
    found = read_base_rule(words, i)
    if not found:
        return None
    rule, used = found
    if ended := read_end(words, i + used, today, rule):
        return ended[0], used + ended[1]
    return rule, used


def read_end(words: list[str], i: int, today: date, rule: str) -> tuple[str, int] | None:
    """`until dec 10` at words[i], as the end of a rule with none yet, and the words used. "Until 9pm" is a time's."""
    if i + 1 >= len(words) or words[i] not in ("until", "till") or {"UNTIL", "COUNT"} & set(rule_parts(rule)):
        return None
    found = read_date(words, i + 1, today)
    return (with_end(rule, found[0]), 1 + found[1]) if found else None


def nth(word: str) -> int | None:
    """Which one a word says: "1st", "first", "last" (-1)."""
    if word in ORDINALS:
        return ORDINALS[word]
    match = DAY_NUMBER.match(word)
    return int(match[1]) if match and not word.isdecimal() and 1 <= int(match[1]) <= 31 else None


def month_days(words: list[str], i: int) -> tuple[str, int, str] | None:
    """The days of a month from words[i] on ("on the 1st", "the 1st and 15th", "last day", "on the first monday", 15),
    as an RRULE part, the words used, and whose month it is when that's said too ("of every month": "every"). The
    audit, 23 Dec: "rent every month on the 1st" repeated on the day it was typed."""
    j, days = i, []
    while j < len(words) and words[j] in ("on", "the"):
        j += 1
    while j < len(words):
        joined = bool(days) and words[j] == "and"
        said = words[j + joined] if j + joined < len(words) else ""
        # a bare number is a day only first or after "and": "rent on the 1st 10 dollars"
        bare = int(said) if said.isdecimal() and 1 <= int(said) <= 31 and (joined or not days) else None
        day = nth(said) or bare
        if day is None:
            break
        days.append(day)
        j += 1 + joined
    following = words[j] if j < len(words) else ""
    if not days or (-1 in days and following != "day" and following not in WEEKDAY_NAMES):
        return None
    if following in WEEKDAY_NAMES and all(d <= 5 for d in days):
        part = "BYDAY=" + ",".join(f"{d}{RRULE_DAYS[WEEKDAY_NAMES[following]]}" for d in days)
        j += 1
    else:
        part = "BYMONTHDAY=" + ",".join(str(d) for d in days)
        j += following == "day"
    if words[j : j + 2] == ["of", "month"]:
        return part, j + 2 - i, "the"
    whose = words[j + 1] if words[j : j + 1] == ["of"] and words[j + 2 : j + 3] == ["month"] else ""
    return (part, j + 3 - i, whose) if whose in ("the", "every", "each") else (part, j - i, "")


def read_base_rule(words: list[str], i: int) -> tuple[str, int] | None:
    word = words[i]
    following = words[i + 1] if i + 1 < len(words) else ""
    if word.startswith("rrule:"):
        rule = word.removeprefix("rrule:").upper()
        return (rule, 1) if is_valid_rule(rule) else None
    if word == "day":
        return "FREQ=DAILY", 1
    if word == "week":
        return "FREQ=WEEKLY", 1
    if word in ("weekdays", "weekday"):  # "every weekday" (8 Nov: it was read as one day, today)
        return "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", 1
    if word in ("weekend", "weekends"):
        return "FREQ=WEEKLY;BYDAY=SA,SU", 1
    if word == "month" and (days := month_days(words, i + 1)):  # every month 1, every month on the last friday
        return f"FREQ=MONTHLY;{days[0]}", 1 + days[1]
    if (n := nth(word)) and (days := month_days(words, i)):
        # every 1st, every last friday, every 2nd tuesday: the month's; "every second tuesday" is every other one, and
        # neither "every 3rd day" nor "every fifth chapter" is a day of a month
        whole = word not in ORDINALS or days[0].startswith("BYDAY")
        if days[2] or (whole and following not in UNITS and not (word == "second" and following in WEEKDAY_NAMES)):
            return f"FREQ=MONTHLY;{days[0]}", days[1]
        if following in UNITS and n > 1:
            return f"FREQ={UNITS[following]};INTERVAL={n}", 2
    if word in UNITS and not following.isdecimal():  # every month, every year ("month 40" is no day of a month)
        return f"FREQ={UNITS[word]}", 1
    if word == "other" and following in UNITS:  # every other week
        return f"FREQ={UNITS[following]};INTERVAL=2", 2
    if word in ("other", "second") and (listed := days_said(words, i + 1))[0]:  # every other tuesday, or tue and thu
        return f"FREQ=WEEKLY;INTERVAL=2;BYDAY={','.join(listed[0])}", 1 + listed[1]
    if word == "fortnight":
        return "FREQ=WEEKLY;INTERVAL=2", 1
    if word.isdecimal() and 1 <= int(word) <= 99 and following.rstrip("s") in UNITS:  # every 4 weeks, every 3 days
        return f"FREQ={UNITS[following.rstrip('s')]};INTERVAL={int(word)}", 2
    if (match := EVERY_N_WEEKS.match(word)) and (listed := days_said(words, i + 1))[0]:
        return f"FREQ=WEEKLY;INTERVAL={int(match[1])};BYDAY={','.join(listed[0])}", 1 + listed[1]
    listed = days_said(words, i)
    return (f"FREQ=WEEKLY;BYDAY={','.join(listed[0])}", listed[1]) if listed[0] else None


def days_said(words: list[str], i: int) -> tuple[list[str], int, bool]:
    """Weekdays from words[i] on ("mon wed fri", "tuesdays and thursdays", "mon,wed", "mon-wed, fri"): as RRULE days,
    how many words, and whether any was plural ("mondays")."""
    days: list[str] = []
    used, plural = 0, False
    while i + used < len(words):
        joined = bool(days) and words[i + used] == "and"
        said = words[i + used + joined] if i + used + joined < len(words) else ""
        one = ",".join(n[:-1] if n.endswith("s") and n[:-1] in FULL_DAYS else n for n in said.split(","))
        found = byday(one)
        if not found:
            break
        plural = plural or one != said
        days += [d for d in found.split(",") if d not in days]
        used += 1 + joined
    if not days:
        days, used, _ = timetable(words, i)
    return days, used, plural


def timetable(words: list[str], i: int) -> tuple[list[str], int, bool]:
    """Days as a class timetable writes them from words[i] on ("MWF", "T/Th", "Tu Th", "tue/thu"): as RRULE days, how
    many words, and whether they can be nothing else. "MW", "TR" and "sat/sun" are those days only beside a time or
    after "every" (24 Dec, the audit: "class mwf 10am" was one event, that morning, called "class mwf")."""
    word = words[i] if i < len(words) else ""
    if found := RUN_TOGETHER.get(word) or BESIDE_A_TIME.get(word):
        return found.split(","), 1, word in RUN_TOGETHER
    parts, used, names = word.split("/"), 1, WEEKDAY_NAMES
    if len(parts) < 2 or parts[0] not in WEEKDAY_NAMES:
        names = DAY_LETTERS
        if word.count("-") > 1:
            parts = word.split("-")  # "m-w-f"
        elif len(parts) < 2:  # "T Th"; not "dinner w f…", where the w is "with"
            used = next((n for n, w in enumerate(words[i:]) if w not in DAY_LETTERS), len(words) - i)
            parts = [] if word == "w" else words[i : i + used]
    numbers = [names.get(p, -1) for p in parts]
    # each once, letters in the week's order; "T/F" is true or false
    in_order = names is WEEKDAY_NAMES or numbers == sorted(numbers)
    if len(numbers) < 2 or -1 in numbers or len(set(numbers)) < len(numbers) or not in_order or parts == ["t", "f"]:
        return [], 0, False
    sure = names is DAY_LETTERS and (len(numbers) > 2 or parts[-1] == "th")
    return [RRULE_DAYS[n] for n in numbers], used, sure


def byday(word: str) -> str | None:
    """The days "mon,wed" or "mon-fri" says, as an RRULE's, each once."""
    days: list[str] = []
    for name in filter(None, word.split(",")):  # "monday," in a list with spaces
        first, dash, last = name.partition("-")
        if first not in WEEKDAY_NAMES or (dash and last not in WEEKDAY_NAMES):
            return None
        start = WEEKDAY_NAMES[first]
        days += [RRULE_DAYS[(start + n) % 7] for n in range((WEEKDAY_NAMES[last or first] - start) % 7 + 1)]
    return ",".join(dict.fromkeys(days)) or None


def is_valid_rule(rule: str) -> bool:
    try:
        repeat, _ = rule_and_skips(rule)
        times_of_rule(repeat, datetime(2026, 1, 1))
    except (ValueError, TypeError):
        return False
    return True


def rule_and_skips(rule: str) -> tuple[str, set[datetime]]:
    """A stored rule apart from the times it skips: `EXDATE=20261124T100000,…` (local), as a calendar feed's EXDATE
    cancels one week's lecture. Everything else reads the rule as it is and passes that part over."""
    parts = rule.split(";")
    skips = {
        datetime.strptime(moment, "%Y%m%dT%H%M%S")
        for part in parts
        if part.upper().startswith("EXDATE=")
        for moment in part.split("=", 1)[1].split(",")
        if moment
    }
    kept = [local_until(p) for p in parts if not p.upper().startswith("EXDATE=")]
    return ";".join(kept), skips


def skips_at(rule: str, clock: time) -> str:
    """The rule with the times it skips at `clock` on their days: a repeat's due at 5pm is made at its day's start."""
    return ";".join(
        re.sub(r"T\d{6}", f"T{clock:%H%M%S}", part) if part.upper().startswith("EXDATE=") else part
        for part in rule.split(";")
    )


def skips_moved(rule: str, by: timedelta) -> str:
    """The rule with the times it skips moved as its times are."""

    def moved(at: re.Match[str]) -> str:
        return (datetime.strptime(at[0], "%Y%m%dT%H%M%S") + by).strftime("%Y%m%dT%H%M%S")

    return ";".join(
        re.sub(r"\d{8}T\d{6}", moved, part) if part.upper().startswith("EXDATE=") else part for part in rule.split(";")
    )


SHORT_MONTHS = "SKIP=BACKWARD"  # the calendar standard's (RFC 7529) "a day the month hasn't got is its last"
OWN_DAY = "X-DAY="  # the day of the month a rule that names none is on, when its start is a shorter month's last


def on_last_days(rule: str, own_day: int | None = None) -> str:
    """The rule on the last day of a month too short for its day (24 Dec, the user's answer: "every month on the 31st"
    was skipped in the shorter ones): how Friday's own to-dos and routines are read. A calendar's events pass such a
    month over, as Google does. `own_day`: the day it's on, for "every month" begun on one of those last days."""
    return ";".join([without_own_day(rule), *([f"{OWN_DAY}{own_day}"] if own_day else []), SHORT_MONTHS])


def own_day_of(rule: str) -> int | None:
    """The day of the month a rule has kept (`on_last_days`)."""
    kept = rule_parts(rule).get(OWN_DAY[:-1])
    return int(kept) if kept else None


def without_own_day(rule: str) -> str:
    """The rule as anything but Friday writes it."""
    return ";".join(p for p in rule.split(";") if not p.upper().startswith((OWN_DAY, SHORT_MONTHS)))


def times_of_rule(rule: str, dtstart: datetime) -> Iterator[datetime]:
    """A rule's times from `dtstart` on, with nothing left out yet. One on the last day of a shorter month (`SKIP=`,
    `on_last_days`) is read as on its days and every month's last, and that last is kept where the month has no such
    day; so many times (COUNT) are counted after."""
    parts, plain = rule_parts(rule), without_own_day(rule)
    kept = own_day_of(rule)
    said = [int(d) for d in parts.get("BYMONTHDAY", "").split(",") if d] or [kept or dtstart.day]
    by_date = parts.get("FREQ") in ("MONTHLY", "YEARLY") and {"BYDAY", *SET_DATE_PARTS}.isdisjoint(parts)
    if SHORT_MONTHS not in rule.upper() or not by_date or max(said) < 29:
        return iter(rrulestr(plain, dtstart=dtstart))
    asked = {k: v for k, v in rule_parts(plain).items() if k != "COUNT"}
    if parts["FREQ"] == "YEARLY" and "BYMONTHDAY" not in parts:
        asked.setdefault("BYMONTH", str(dtstart.month))
    asked["BYMONTHDAY"] = ",".join(map(str, sorted({*said, -1})))

    def its_own(at: datetime) -> bool:
        length = calendar.monthrange(at.year, at.month)[1]
        return bool({at.day, at.day - length - 1} & set(said)) or (at.day == length and max(said) > length)

    times = filter(its_own, rrulestr(";".join(f"{k}={v}" for k, v in asked.items()), dtstart=dtstart))
    return islice(times, int(parts["COUNT"])) if "COUNT" in parts else times


def local_until(part: str) -> str:
    """An end written in UTC (`UNTIL=20261210T150000Z`, as Google, Canvas and Outlook write it) as the end of that day,
    in the local times the rule's start is in: dateutil refuses UTC against a local start, and the repeat never came
    in (audit, 8 Nov). Repeats here are at most daily, so the end of that day keeps its last time and adds none. An
    end that's only a date (`UNTIL=20261204`, the usual way in a feed) is that day too: dateutil takes it for the
    midnight the day begins at (24 Dec, the audit: "until Dec 4", and nothing due on Dec 4)."""
    name, _, until = part.upper().partition("=")
    if name == "UNTIL" and (until.endswith("Z") or (len(until) == 8 and until.isdecimal())):
        return f"UNTIL={until[:8]}T235959"
    return part


def local_rule(rule: str, tz: str) -> str:
    """A calendar's rule with its end on `tz`'s clock: Google, the Mac and a feed write it in UTC, and the end of
    10 Dec in New York is 11 Dec there (23 Dec, the audit: "until Dec 11", and a class on a day it has none)."""
    parts = rule.split(";")
    for i, part in enumerate(parts):
        if part.upper().startswith("UNTIL=") and part.upper().endswith("Z"):
            at = datetime.fromisoformat(until_local(part[6:].upper(), tz))
            parts[i] = f"UNTIL={at:%Y%m%dT%H%M%S}"
    return ";".join(parts)


def rule_parts(rule: str) -> dict[str, str]:
    return dict(part.split("=", 1) for part in rule.upper().split(";") if "=" in part)


def describe(rule: str) -> str:
    parts = rule_parts(rule)
    text = describe_frequency(parts)
    if "UNTIL" in parts:
        until = datetime.strptime(parts["UNTIL"][:8], "%Y%m%d")
        text += f" until {month_day(until)}"
    if "COUNT" in parts:
        text += f", {parts['COUNT']} time{'s' if parts['COUNT'] != '1' else ''}"
    return text


def describe_frequency(parts: dict[str, str]) -> str:
    interval = int(parts.get("INTERVAL", "1"))
    freq = parts.get("FREQ")
    if freq == "DAILY":
        return "Every day" if interval == 1 else f"Every {interval} days"
    if freq == "WEEKLY":
        return describe_weekly(parts.get("BYDAY", "").split(",") if "BYDAY" in parts else [], interval)
    if freq == "MONTHLY":
        every = "Monthly" if interval == 1 else f"Every {interval} months"
        on = monthly_days(parts)
        if on and "SKIP" in parts and {"29", "30", "31"} & set(parts.get("BYMONTHDAY", "").split(",")):
            on += ", or a shorter month's last day"  # Friday's own (`on_last_days`): some months haven't got its day
        return f"{every} on the {on}" if on else every
    if freq == "YEARLY":
        return "Yearly" if interval == 1 else f"Every {interval} years"
    return f"Repeats ({';'.join(f'{k}={v}' for k, v in parts.items())})"


def monthly_days(parts: dict[str, str]) -> str | None:
    """A month's days as said: "1st and 15th", "last day", "2nd Tuesday" (a calendar feed's `BYMONTHDAY=1,15` was a
    crash, audit 12 Nov); None when the rule names none, or names them in a way this doesn't say."""
    said: list[str | None] = []
    for day in filter(None, parts.get("BYMONTHDAY", "").split(",")):
        if not re.fullmatch(r"-?\d{1,2}", day):
            return None
        said.append("last day" if day == "-1" else ordinal(int(day)) if int(day) > 0 else None)
    for day in filter(None, parts.get("BYDAY", "").split(",")):
        found = re.fullmatch(r"([+-]?\d)?(MO|TU|WE|TH|FR|SA|SU)", day)
        if not found or not found[1] or found[1] in ("0", "+0", "-0"):
            return None
        n = int(found[1])
        name = calendar.day_name[RRULE_DAYS.index(found[2])]
        said.append(f"last {name}" if n == -1 else f"{ordinal(n)} {name}" if n > 0 else None)
    words = [w for w in said if w is not None]
    return join_words(words) if words and len(words) == len(said) else None


def describe_weekly(days: list[str], interval: int) -> str:
    if not days:
        return {1: "Every week", 2: "Every other week"}.get(interval, f"Every {interval} weeks")
    if set(days) == WEEKDAYS_SET and interval == 1:
        return "Every weekday"
    full = [calendar.day_name[RRULE_DAYS.index(d)] for d in days]
    if len(days) == 1:
        if interval == 1:
            return f"Every {full[0]}"
        if interval == 2:
            return f"Every other {full[0]}"
        return f"Every {interval} weeks on {full[0]}"
    listed = join_words([calendar.day_abbr[RRULE_DAYS.index(d)] for d in days])
    if interval == 1:
        return f"Every {listed}"
    return f"Every {'other week' if interval == 2 else f'{interval} weeks'} on {listed}"


def join_words(words: list[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def ordinal(n: int) -> str:
    suffix = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def occurrences(rule: str, dtstart: datetime, start: datetime, end: datetime) -> list[datetime]:
    """Local occurrence times in [start, end), less the ones it skips. Local, so a weekly 08:00 stays 08:00 across
    DST changes."""
    repeat, skips = rule_and_skips(rule)
    until_then = takewhile(lambda t: t < end, times_of_rule(repeat, dtstart))
    return [t for t in until_then if t >= start and t not in skips]


def next_occurrence(rule: str, dtstart: datetime, after: datetime) -> datetime | None:
    repeat, skips = rule_and_skips(rule)
    return next((t for t in times_of_rule(repeat, dtstart) if t > after and t not in skips), None)


def rule_days(rule: str, first: date, last: date) -> list[date]:
    """The days a rule names from `first` to `last`, every week's or month's, whenever it began and ends."""
    kept = {k: v for k, v in rule_parts(rule).items() if k not in ("INTERVAL", "COUNT", "UNTIL", "EXDATE")}
    named = ";".join(f"{k}={v}" for k, v in kept.items())
    start = datetime.combine(first, time())
    return [t.date() for t in occurrences(named, start, start, datetime.combine(last + timedelta(days=1), time()))]


def names_days(rule: str) -> bool:
    """Whether a rule says its days ("every friday", "on the 1st") rather than only how often ("every month")."""
    return not {"BYDAY", "BYMONTHDAY"}.isdisjoint(rule_parts(rule))


def day_due_on(rule: str, due: date) -> date:
    """The day of a repeat whose time comes due on `due`: the last of the rule's days by then, so "pset every friday
    due sunday" is each Friday's, due two days on (24 Dec, the audit: counted from the Monday it was typed, it was due
    every Thursday). The due's own day when the rule names none: "rent every month due the 1st"."""
    days = rule_days(rule, due - timedelta(days=400), due) if names_days(rule) else []
    return days[-1] if days else due


def counted_on(new_rule: str, old_rule: str, dtstart: datetime, day: date) -> str:
    """A repeat split on `day` that ends after so many times keeps counting: its new part ends after what's left
    (8 Nov: "10 times", changed from the 5th, made 14)."""
    found = re.search(r"COUNT=(\d+)", new_rule, re.IGNORECASE)
    if not found:
        return new_rule
    total = int(found[1])
    before = len(occurrences(old_rule, dtstart, dtstart, datetime.combine(day, datetime.min.time())))
    return re.sub(r"COUNT=\d+", f"COUNT={max(1, total - before)}", new_rule, flags=re.IGNORECASE)


def with_end(rule: str, last: date | None = None, times: int | None = None) -> str:
    """The rule ending on `last` (its times that day included), or after `times` times, or never with neither."""
    kept = [part for part in rule.split(";") if not part.upper().startswith(("UNTIL=", "COUNT="))]
    if times is not None:
        kept.append(f"COUNT={times}")
    elif last is not None:
        kept.append(f"UNTIL={last:%Y%m%d}T235959")
    return ";".join(kept)


def last_day(rule: str, dtstart: datetime) -> date | None:
    """The day of a rule's last time: its UNTIL's, or its COUNT-th time's; None if it never ends."""
    parts = rule_parts(rule)
    if "COUNT" in parts:
        times = occurrences(rule, dtstart, dtstart, dtstart + timedelta(days=366 * 50))
        return times[-1].date() if times else dtstart.date()
    if "UNTIL" in parts:
        return datetime.strptime(parts["UNTIL"][:8], "%Y%m%d").date()
    return None


def ending_before(rule: str, day: date) -> str:
    """The rule cut off so its last occurrence is before `day` (editing a series from a date on)."""
    kept = [part for part in rule.split(";") if not part.upper().startswith(("UNTIL=", "COUNT="))]
    return ";".join([*kept, f"UNTIL={day - timedelta(days=1):%Y%m%d}T235959"])


def days_shifted(rule: str, by: timedelta) -> str:
    """The rule with its weekdays and days of the month `by` a day or so on, as the repeat's own clock has them:
    Wednesdays at 1am in Vienna are Tuesday evenings in New York. "The 2nd Tuesday" stays as it's said."""
    out = []
    for part in rule.split(";"):
        key, _, value = part.partition("=")
        if key.upper() == "BYDAY" and all(d in RRULE_DAYS for d in value.split(",")):
            value = ",".join(RRULE_DAYS[(RRULE_DAYS.index(d) + by.days) % 7] for d in value.split(","))
        elif key.upper() == "BYMONTHDAY":
            value = ",".join(str(month_day_on(int(d), by.days)) for d in value.split(","))
        out.append(f"{key}={value}" if _ else part)
    return ";".join(out)


def month_day_on(day: int, by: int) -> int:
    """A day of the month `by` days on: the one before the 1st is the last (-1), the one after the last the 1st."""
    moved = day + by
    if moved == 0:
        return -1 if day > 0 else 1
    return moved if moved <= 31 else 1


SET_DATE_PARTS = ("BYYEARDAY", "BYWEEKNO", "BYSETPOS", "BYEASTER")


def moved_rule(rule: str, old_day: date, new_day: date) -> str | None:
    """The rule once its time on `old_day` moves to `new_day` (5 Nov: "change jaspers bday to nov 6 yearly"): a
    weekday it names, or the day of the month or the month, becomes the new day's; the others stay. None when the
    move can't be said in the rule: two days of a month, the second Tuesday, a weekday it repeats on already."""
    out = []
    shift = new_day - old_day
    days = rule_parts(rule).get("BYDAY", "").split(",")
    for part in rule.split(";"):
        key, _, value = part.partition("=")
        name = key.upper()
        if name == "BYDAY":
            old, new = RRULE_DAYS[old_day.weekday()], RRULE_DAYS[new_day.weekday()]
            if old not in days or (new != old and new in days):
                return None
            value = ",".join(new if d == old else d for d in days)
        elif name in ("BYMONTHDAY", "BYMONTH"):
            was, now = (old_day.day, new_day.day) if name == "BYMONTHDAY" else (old_day.month, new_day.month)
            if value != str(was):
                return None
            value = str(now)
        elif name in SET_DATE_PARTS:
            return None
        elif name == "UNTIL" and shift.days > 0 and len(days) == 1:
            # Every time moves later, so the last one does too rather than falling past the end.
            end = datetime.strptime(value[:8], "%Y%m%d") + shift
            value = f"{end:%Y%m%d}{value[8:]}"
        out.append(f"{key}={value}" if _ else part)
    return ";".join(out)
