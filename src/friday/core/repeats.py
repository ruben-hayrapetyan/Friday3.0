"""A calendar's repeat as a rule the phone draws (11 Dec, the user: "what's stopping the calendar from being shown 10
years ahead", then "do the proper fix"): instead of every time of a weekly club for years, the repeat once, as its
calendar keeps it (RFC 5545's RRULE), its first time and length, and the times taken out of it. The phone works out
which days it falls on (iPhone/Sources/Repeats.swift); this module reads a calendar's rule into the parts the phone
knows, says whether it knows them all, turns a count into its last time, and expands one the phone doesn't (the
reference both are checked against, by `dateutil`, in tests/phone/repeats.json).

Times are local wall-clock strings ("2026-10-20T19:00"): a 7pm class stays at 7pm across the clocks changing."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from dateutil import rrule as du

FREQS = ("DAILY", "WEEKLY", "MONTHLY", "YEARLY")
DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
KNOWN = {"FREQ", "INTERVAL", "BYDAY", "BYMONTHDAY", "BYMONTH", "COUNT", "UNTIL", "WKST"}
LOCAL = "%Y-%m-%dT%H:%M"


def parse(text: str) -> dict[str, str]:
    """An RRULE's parts by name ("FREQ=WEEKLY;BYDAY=TU,TH" → {"FREQ": "WEEKLY", "BYDAY": "TU,TH"})."""
    parts = {}
    for piece in text.removeprefix("RRULE:").split(";"):
        name, _, value = piece.partition("=")  # pragma: no mutate (a rule's values have no "=")
        if name.strip():
            parts[name.strip().upper()] = value.strip()
    return parts


def ordinal_day(token: str) -> tuple[int, str] | None:
    """ "2TU" → (2, "TU"), "-1FR" → (-1, "FR"), "MO" → (0, "MO"); None for one that isn't a day."""
    day = token[-2:].upper()
    number = token[:-2]
    if day not in DAYS:
        return None
    try:
        n = int(number) if number not in ("", "+") else 0
    except ValueError:
        return None
    return n, day


def drawable(parts: dict[str, str]) -> bool:
    """Whether the phone draws this repeat itself: only the parts it knows, each a value it knows (a numbered weekday
    in a month, or in a year's month; days of a month from either end)."""
    if set(parts) - KNOWN or parts.get("FREQ") not in FREQS:
        return False
    try:
        if int(parts.get("INTERVAL", "1")) < 1:
            return False
        days = [ordinal_day(t) for t in parts["BYDAY"].split(",")] if parts.get("BYDAY") else []
        month_days = [int(x) for x in parts["BYMONTHDAY"].split(",")] if parts.get("BYMONTHDAY") else []
        months = [int(x) for x in parts["BYMONTH"].split(",")] if parts.get("BYMONTH") else []
    except ValueError:
        return False
    if any(d is None for d in days) or any(not (1 <= abs(n) <= 31) for n in month_days):
        return False
    if any(not 1 <= m <= 12 for m in months) or parts.get("WKST", "MO") not in DAYS:
        return False
    numbered = [n for n, _ in days if n]  # type: ignore[misc]
    if numbered and (parts["FREQ"] not in ("MONTHLY", "YEARLY") or any(not 1 <= abs(n) <= 5 for n in numbered)):
        return False
    return not (numbered and parts["FREQ"] == "YEARLY" and not months)  # "20th Monday of the year": not the phone's


def until_local(value: str, tz: str) -> str:
    """An RRULE's UNTIL as a local time: a date ends after that day; a UTC time ("…Z") in your zone; else as written."""
    if len(value) == 8:
        return datetime.strptime(value, "%Y%m%d").strftime("%Y-%m-%dT23:59")
    if value.endswith("Z"):
        at = datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=ZoneInfo("UTC"))
        return at.astimezone(ZoneInfo(tz)).strftime(LOCAL)
    return datetime.strptime(value, "%Y%m%dT%H%M%S").strftime(LOCAL)


def rule_of(parts: dict[str, str], start: datetime) -> du.rrule:
    """The rule as dateutil reads it, from `start` (local, no zone), without its UNTIL (given separately)."""
    text = ";".join(f"{k}={v}" for k, v in parts.items() if k != "UNTIL")
    return du.rrulestr(text, dtstart=start, ignoretz=True)  # type: ignore[return-value]  # pragma: no mutate (no zone in it)


def times(
    parts: dict[str, str], start: str, tz: str, after: str, before: str, gone: set[str] | None = None
) -> list[str]:
    """The repeat's times (local starts) from `after` to before `before`, its UNTIL kept, `gone` taken out: the
    reference the phone's drawing is held to, and the times of a repeat the phone doesn't draw."""
    first = datetime.strptime(start, LOCAL)
    last = datetime.strptime(until_local(parts["UNTIL"], tz), LOCAL) if parts.get("UNTIL") else None
    low, high = datetime.strptime(after, LOCAL), datetime.strptime(before, LOCAL)
    out = []
    for at in rule_of(parts, first).between(low, high, inc=True):
        if (last is None or at <= last) and at < high:
            text = at.strftime(LOCAL)
            if text not in (gone or set()):
                out.append(text)
    return out


def last_time(parts: dict[str, str], start: str) -> str | None:
    """A counted repeat's last time ("COUNT=10" → the tenth), so the phone needs only an end; None if it has no
    count."""
    if not parts.get("COUNT"):
        return None
    found = list(rule_of(parts, datetime.strptime(start, LOCAL)))
    return found[-1].strftime(LOCAL) if found else start


def for_phone(rule: str, start: str, tz: str) -> dict[str, Any] | None:
    """The repeat in the parts the phone draws: how often, every how many, which days and months, its end (a count
    made its last time); None when the phone doesn't draw it (`drawable`)."""
    parts = parse(rule)
    if not drawable(parts):
        return None
    until = until_local(parts["UNTIL"], tz) if parts.get("UNTIL") else last_time(parts, start)
    split = lambda name: [p for p in parts[name].split(",") if p] if parts.get(name) else []  # noqa: E731
    return {
        "freq": parts["FREQ"],
        "interval": int(parts.get("INTERVAL", "1")),
        "by_day": split("BYDAY"),
        "by_month_day": [int(x) for x in split("BYMONTHDAY")],
        "by_month": [int(x) for x in split("BYMONTH")],
        "until": until,
        "wkst": parts.get("WKST", "MO"),
    }
