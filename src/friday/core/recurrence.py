"""Repeats: shorthand → RRULE, RRULE → words, and expansion in local time (DESIGN §6.3)."""

import calendar
import re
from datetime import date, datetime, timedelta

from dateutil.rrule import rrulestr

from friday.core.dates import WEEKDAY_NAMES, month_day, read_date

RRULE_DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
WEEKDAYS_SET = {"MO", "TU", "WE", "TH", "FR"}
EVERY_N_WEEKS = re.compile(r"^(\d+)w$")
UNITS = {"day": "DAILY", "week": "WEEKLY", "month": "MONTHLY", "year": "YEARLY"}
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "last": -1}
NTH = re.compile(r"^(\d{1,2})(?:st|nd|rd|th)$")


def read_repeat(words: list[str], i: int, today: date) -> tuple[str, int] | None:
    """The RRULE for the shorthand starting at words[i] and how many words it used."""
    found = read_base_rule(words, i)
    if not found:
        return None
    rule, used = found
    if i + used + 1 < len(words) and words[i + used] == "until":
        until = read_date(words, i + used + 1, today)
        if until:
            rule += f";UNTIL={until[0]:%Y%m%d}T235959"
            used += 1 + until[1]
    return rule, used


def nth(word: str) -> int | None:
    """Which one a word says: "1st", "first", "last" (-1)."""
    if word in ORDINALS:
        return ORDINALS[word]
    match = NTH.match(word)
    return int(match[1]) if match and 1 <= int(match[1]) <= 31 else None


def month_days(words: list[str], i: int) -> tuple[str, int, str] | None:
    """The days of a month from words[i] on ("on the 1st", "the 1st and 15th", "last day", "on the first monday", 15),
    as an RRULE part, the words used, and whose month it is when that's said too ("of every month": "every"). The
    audit, 23 Dec: "rent every month on the 1st" repeated on the day it was typed."""
    j, days = i, []
    while j < len(words) and words[j] in ("on", "the"):
        j += 1
    while j < len(words):
        said = words[j].rstrip(",")
        day = nth(said) or (int(said) if said.isdecimal() and 1 <= int(said) <= 31 else None)
        if day is None:
            break
        days.append(day)
        more = j + 2 if words[j + 1 : j + 2] == ["and"] else j + 1
        j = more if more < len(words) and nth(words[more].rstrip(",")) else j + 1
    following = words[j] if j < len(words) else ""
    if not days or (-1 in days and following != "day" and following not in WEEKDAY_NAMES):
        return None
    if following in WEEKDAY_NAMES and all(d <= 5 for d in days):
        part = "BYDAY=" + ",".join(f"{d}{RRULE_DAYS[WEEKDAY_NAMES[following]]}" for d in days)
        j += 1
    else:
        part = "BYMONTHDAY=" + ",".join(str(d) for d in days)
        j += following == "day"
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
    if word == "month" and (days := month_days(words, i + 1)):  # every month 1, every month on the last friday
        return f"FREQ=MONTHLY;{days[0]}", 1 + days[1]
    # every 1st, every last friday, every 2nd tuesday of the month; without "of the month" "every second tuesday" is
    # every other one, and "every 3rd day" is no day of a month
    if nth(word) and (days := month_days(words, i)):
        monthly = following not in UNITS and (following not in WEEKDAY_NAMES or nth(word) in (1, -1))
        if days[2] or monthly:
            return f"FREQ=MONTHLY;{days[0]}", days[1]
    if word in UNITS and not following.isdecimal():  # every month, every year ("month 40" is no day of a month)
        return f"FREQ={UNITS[word]}", 1
    if word in ("other", "second") and following in UNITS:  # every other week
        return f"FREQ={UNITS[following]};INTERVAL=2", 2
    if word in ("other", "second") and (named := byday(following)):  # every other tuesday
        return f"FREQ=WEEKLY;INTERVAL=2;BYDAY={named}", 2
    if word == "fortnight":
        return "FREQ=WEEKLY;INTERVAL=2", 1
    if word.isdecimal() and 1 <= int(word) <= 99 and following.rstrip("s") in UNITS:  # every 4 weeks, every 3 days
        return f"FREQ={UNITS[following.rstrip('s')]};INTERVAL={int(word)}", 2
    if (match := EVERY_N_WEEKS.match(word)) and (named := byday(following)):
        return f"FREQ=WEEKLY;INTERVAL={int(match[1])};BYDAY={named}", 2
    if byday(word):
        names, used = word.split(","), 1
        while i + used < len(words):  # "mon wed fri" and "tue and thu" as well as "mon,wed,fri"
            nxt = words[i + used]
            if nxt == "and" and i + used + 1 < len(words) and byday(words[i + used + 1]):
                used += 1
            elif byday(nxt):
                names += nxt.split(",")
                used += 1
            else:
                break
        return f"FREQ=WEEKLY;BYDAY={byday(','.join(names))}", used
    return None


def byday(word: str) -> str | None:
    """The days "mon,wed" or "mon-fri" says, as an RRULE's, each once."""
    days: list[str] = []
    for name in word.split(","):
        first, dash, last = name.partition("-")
        if first not in WEEKDAY_NAMES or (dash and last not in WEEKDAY_NAMES):
            return None
        start = WEEKDAY_NAMES[first]
        days += [RRULE_DAYS[(start + n) % 7] for n in range((WEEKDAY_NAMES[last or first] - start) % 7 + 1)]
    return ",".join(dict.fromkeys(days))


def is_valid_rule(rule: str) -> bool:
    try:
        repeat, _ = rule_and_skips(rule)
        rrulestr(repeat, dtstart=datetime(2026, 1, 1))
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


def local_until(part: str) -> str:
    """An end written in UTC (`UNTIL=20261210T150000Z`, as Google, Canvas and Outlook write it) as the end of that day,
    in the local times the rule's start is in: dateutil refuses UTC against a local start, and the repeat never came
    in (audit, 8 Nov). Repeats here are at most daily, so the end of that day keeps its last time and adds none."""
    if part.upper().startswith("UNTIL=") and part.upper().endswith("Z"):
        return f"UNTIL={part.split('=', 1)[1][:8]}T235959"
    return part


def rule_parts(rule: str) -> dict[str, str]:
    return dict(part.split("=", 1) for part in rule.upper().split(";") if "=" in part)


def describe(rule: str) -> str:
    parts = rule_parts(rule)
    text = describe_frequency(parts)
    if "UNTIL" in parts:
        until = datetime.strptime(parts["UNTIL"][:8], "%Y%m%d")
        text += f" until {month_day(until)}"
    if "COUNT" in parts:
        text += f", {parts['COUNT']} times"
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
    return [t for t in rrulestr(repeat, dtstart=dtstart).between(start, end, inc=True) if t < end and t not in skips]


def next_occurrence(rule: str, dtstart: datetime, after: datetime) -> datetime | None:
    repeat, skips = rule_and_skips(rule)
    found = rrulestr(repeat, dtstart=dtstart).after(after)
    while found is not None and found in skips:
        found = rrulestr(repeat, dtstart=dtstart).after(found)
    return found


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
