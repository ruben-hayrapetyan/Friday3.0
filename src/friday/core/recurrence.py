"""Repeats: shorthand → RRULE, RRULE → words, and expansion in local time (DESIGN §6.3)."""

import calendar
import re
from datetime import date, datetime, time, timedelta

from dateutil.rrule import rrulestr

from friday.core.dates import DAY_NUMBER, WEEKDAY_NAMES, month_day, read_date
from friday.core.repeats import until_local

OF_THE_MONTH = (("of", "the", "month"), ("of", "every", "month"), ("of", "each", "month"), ("of", "month"))
RRULE_DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
WEEKDAYS_SET = {"MO", "TU", "WE", "TH", "FR"}
EVERY_N_WEEKS = re.compile(r"^(\d+)w$")
UNITS = {"day": "DAILY", "week": "WEEKLY", "month": "MONTHLY", "year": "YEARLY"}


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
    if word == "month":  # every month 1, every month on the 1st (23 Dec, the audit: it repeated on today's date)
        after = i + 1 + (following == "on")
        after += words[after : after + 1] == ["the"]
        if found := day_of_month(words, after):
            return found[0], after - i + found[1]
    if (numbered := DAY_NUMBER.match(word)) and not word.isdecimal():
        if following in UNITS:  # every 3rd day, every 2nd week
            return (f"FREQ={UNITS[following]};INTERVAL={int(numbered[1])}", 2) if int(numbered[1]) > 1 else None
        if found := day_of_month(words, i):  # every 1st, every 1st and 15th, every 2nd tuesday
            of = next((len(tail) for tail in OF_THE_MONTH if words[i + found[1] :][: len(tail)] == [*tail]), 0)
            return found[0], found[1] + of
    if word in ("weekend", "weekends"):
        return "FREQ=WEEKLY;BYDAY=SA,SU", 1
    if word in UNITS and not following.isdecimal():  # every month, every year ("month 40" is no day of a month)
        return f"FREQ={UNITS[word]}", 1
    if word in ("other", "second") and following in UNITS:  # every other week
        return f"FREQ={UNITS[following]};INTERVAL=2", 2
    if word in ("other", "second") and (listed := day_list(words, i + 1)):  # every other tuesday, or tue and thu
        return f"FREQ=WEEKLY;INTERVAL=2;BYDAY={listed[0]}", 1 + listed[1]
    if word == "fortnight":
        return "FREQ=WEEKLY;INTERVAL=2", 1
    if word.isdecimal() and 1 <= int(word) <= 99 and following.rstrip("s") in UNITS:  # every 4 weeks, every 3 days
        return f"FREQ={UNITS[following.rstrip('s')]};INTERVAL={int(word)}", 2
    if (match := EVERY_N_WEEKS.match(word)) and (listed := day_list(words, i + 1)):
        return f"FREQ=WEEKLY;INTERVAL={int(match[1])};BYDAY={listed[0]}", 1 + listed[1]
    if listed := day_list(words, i):
        return f"FREQ=WEEKLY;BYDAY={listed[0]}", listed[1]
    return None


def day_list(words: list[str], i: int) -> tuple[str, int] | None:
    """The weekdays from words[i] on, "mon wed fri" and "tue and thu" as well as "mon,wed,fri", as a rule's BYDAY, and
    how many words said them."""
    days: list[str] = []
    used = 0
    while i + used < len(words):
        joined = words[i + used] == "and" and used > 0
        named = byday(words[i + used + joined]) if i + used + joined < len(words) else None
        if named is None:
            break
        days += [d for d in named.split(",") if d not in days]
        used += 1 + joined
    return (",".join(days), used) if days else None


def day_of_month(words: list[str], i: int) -> tuple[str, int] | None:
    """The monthly rule for days said by number from words[i] on: "1", "1st and 15th", "2nd tuesday" (the month's
    second; with "second", every other one)."""
    days: list[int] = []
    used = 0
    while i + used < len(words):
        at = i + used + (words[i + used] == "and" and used > 0)
        numbered = DAY_NUMBER.match(words[at]) if at < len(words) else None
        if not numbered or not 1 <= int(numbered[1]) <= 31 or (used and words[at].isdecimal()):
            break
        days.append(int(numbered[1]))
        used = at + 1 - i
    if not days:
        return None
    weekday = byday(words[i + used]) if i + used < len(words) else None
    if weekday and "," not in weekday and max(days) <= 5 and not words[i].isdecimal():
        return "FREQ=MONTHLY;BYDAY=" + ",".join(f"{n}{weekday}" for n in days), used + 1
    return "FREQ=MONTHLY;BYMONTHDAY=" + ",".join(map(str, days)), used


def byday(word: str) -> str | None:
    names = [n for n in word.split(",") if n]  # "monday," in a list with spaces
    if not names or not all(name in WEEKDAY_NAMES for name in names):
        return None
    return ",".join(RRULE_DAYS[WEEKDAY_NAMES[name]] for name in names)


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


def skips_at(rule: str, clock: time) -> str:
    """The rule with the times it skips at `clock` on their days: a repeat's due at 5pm is made at its day's start."""
    return ";".join(
        re.sub(r"T\d{6}", f"T{clock:%H%M%S}", part) if part.upper().startswith("EXDATE=") else part
        for part in rule.split(";")
    )


def local_until(part: str) -> str:
    """An end written in UTC (`UNTIL=20261210T150000Z`, as Google, Canvas and Outlook write it) as the end of that day,
    in the local times the rule's start is in: dateutil refuses UTC against a local start, and the repeat never came
    in (audit, 8 Nov). Repeats here are at most daily, so the end of that day keeps its last time and adds none."""
    if part.upper().startswith("UNTIL=") and part.upper().endswith("Z"):
        return f"UNTIL={part.split('=', 1)[1][:8]}T235959"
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
