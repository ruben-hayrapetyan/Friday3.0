"""What two of your devices said of one thing while they couldn't hear each other (change 1, as drawn: "When two devices
disagree"): the later one stands, and your Inbox asks once. "Your laptop said Friday, 5pm. Your phone, later, said
Thursday, 11:59pm. Planned for Thursday until you say."

Asked of a to-do, an event, a repeat and your settings, where what was said reads differently. Of the rest (what's
logged of a day, a list's order, a color) the later stands with nothing asked. A repeat changed from a day on goes on as
a new one, so one changed on both goes on twice until you say."""

import json
from collections.abc import Callable, Mapping
from datetime import date, datetime, timedelta
from typing import Any, NamedTuple

from friday.api.commands import ApartChoice, ApartOut, ApartQuestion, ApartSayInput, Changed, SeriesDeleteInput
from friday.api.types import Empty
from friday.commands.fitting import hours
from friday.commands.registry import Ctx, command, query
from friday.commands.series import (
    materialize_series,
    pattern,
    remove_future_occurrences,
    series_delete,
    template_title,
)
from friday.commands.whatif import day_said
from friday.core.among import DEVICES
from friday.core.items import FieldError
from friday.core.time import WEEKDAYS, clock_time, clock_times, parse_utc, to_local
from friday.devices.changes import REST, TABLES, THERE, Apart, Said, Step, guessed
from friday.planner.store import kv_get

Row = Mapping[str, Any]


class Words(NamedTuple):
    """One device's answer: as a sentence has it, and all of it where that's too long for one (your notes)."""

    said: str
    text: str | None = None


class Asked(NamedTuple):
    title: str
    words: Callable[[Row], Words]
    until: Callable[[list[Words]], str]  # what stands meanwhile, from everyone's words, the one that stands last


def its(words: list[Words]) -> str:
    return f"It's {words[-1].said} until you say."


# ---- a to-do or an event ----


def day_of(said: str) -> str:
    """ "Friday" of "Friday, 5pm", "Thu, Nov 5" of "Thu, Nov 5, 5pm"."""
    return said.rpartition(", ")[0] or said


def planned(words: list[Words]) -> str:
    days = [day_of(w.said) for w in words]
    return f"Planned for {words[-1].said if days.count(days[-1]) > 1 else days[-1]} until you say."


def when_words(ctx: Ctx, row: Row) -> Words:
    def at(utc: str) -> datetime:
        return to_local(parse_utc(utc), ctx.tz)

    if row["when_kind"] == "fixed" and row["start_utc"] and row["end_utc"]:
        start, end = at(row["start_utc"]), at(row["end_utc"])
        day = day_said(ctx, start.date().isoformat())
        if start.time() == end.time() == datetime.min.time():
            last = end.date() - timedelta(days=1)
            return Words(day if last <= start.date() else f"{day} to {day_said(ctx, last.isoformat())}")
        return Words(f"{day}, {clock_time(start)}–{clock_time(end)}")
    due = at(row["due_utc"]) if row["due_utc"] else None
    said = f"{day_said(ctx, due.date().isoformat())}, {clock_time(due)}" if due else "no due date"
    if row["release_utc"]:
        said += f" (not before {day_said(ctx, at(row['release_utc']).date().isoformat())})"
    return Words(said)


def length_words(row: Row) -> Words:
    units = {k: hours(15 * v) for k, v in row.items() if k.endswith("_units") and v is not None}
    if row["amount"] == "open":
        return Words("as long as it takes")
    if row["amount"] == "target":
        return Words(f"{units.get('target_units', 'some time')} a week")
    if row["amount"] == "elastic":
        low, high = units.get("min_units"), units.get("max_units")
        return Words(f"{low}" if low == high else f"{low} to {high}")
    return Words(units.get("duration_units", "no length yet"))


def tag_words(ctx: Ctx, row: Row) -> Words:
    area = ctx.db.fetch("areas", {"id": row["area_id"]}) if row["area_id"] else None
    said = [row["preset"], (area or {}).get("name"), *json.loads(row["tags"])]
    return Words(", ".join(dict.fromkeys(filter(None, said))) or "nothing in particular")


def project_words(ctx: Ctx, row: Row) -> Words:
    project = ctx.db.fetch("items", {"id": row["parent_id"]}) if row["parent_id"] else None
    return Words(project["title"] if project else "no project")


STATUS = {"todo": "still to do", "done": "done", "dropped": "dropped", "skipped": "skipped"}


def of_an_item(ctx: Ctx, part: str, title: str, rows: list[Row]) -> Asked | None:
    if part == "when":
        event = any(r["when_kind"] == "fixed" for r in rows)
        return Asked(f"When is {title}{'' if event else ' due'}?", lambda r: when_words(ctx, r), planned)
    if part == "status":
        done = any(r["status"] == "done" for r in rows)
        ask = f"Is {title} done?" if done else f"Do you still plan to do {title}?"
        return Asked(ask, lambda r: Words(STATUS[r["status"]]), its)
    if part == "notes":
        return Asked(f"Which notes should {title} have?", lambda r: Words("", r["notes"] or "No notes"), its)
    if part == REST and len({r["location"] for r in rows}) > 1:
        return Asked(f"Where is {title}?", lambda r: Words(r["location"] or "nowhere in particular"), its)
    return {
        "title": Asked("What's it called?", lambda r: Words(f"“{r['title']}”"), its),
        "length": Asked(f"How long is {title}?", length_words, its),
        "tags": Asked(f"What is {title}?", lambda r: tag_words(ctx, r), its),
        "project": Asked(f"Which project is {title} part of?", lambda r: project_words(ctx, r), its),
    }.get(part)


# ---- your settings ----

SETTINGS = {
    "sleep": "your sleep", "daily_cap": "the most work in a day", "presets": "your kinds", "clock": "the clock",
    "event_kinds": "time around events", "kind_order": "which kinds come first", "school": "being in school",
    "short_term_first": "the Short term list coming first", "sleep_tracking": "tracking sleep",
    "meal_tracking": "tracking meals", "rules": "your rules", "paces": "your paces", "pace": "your pace",
    "templates": "the steps a project starts with", "notes": "what you've told Friday about yourself",
    "categories": "your categories", "busy": "what counts as busy", "breaks": "your breaks", "look": "how Friday looks",
    "pointless_late": "work that's pointless late", "fading_late": "work that matters less when it's late",
    "sittings": "how long you work in one go", "calendar_look": "how your calendars look", "notify": "notifications",
    "todo_view": "how the To-do page lists your work", "energy_map": "your energy", "time": "your time zone and day",
}  # fmt: skip
DAYS = dict(zip(WEEKDAYS, ("Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays"),
                strict=True))  # fmt: skip


def value_words(value: Any) -> str | None:
    """A setting's value, where it's short enough to say."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int | float):
        return f"{value:g}"
    if isinstance(value, str):
        return clock_times(value)
    if isinstance(value, dict) and value.get("bedtime") and value.get("wake"):
        return f"to bed {clock_time(value['bedtime'])}, up {clock_time(value['wake'])}"
    return None


def of_a_setting(name: str, part: str) -> Asked | None:
    entry = part.removeprefix("=")
    if name not in SETTINGS or part in ("kind", "order"):
        return None
    on = f" on {DAYS[entry]}" if entry in DAYS else f": {entry}" if part != "whole" and name in ("presets",) else ""
    return Asked(f"Which do you want for {SETTINGS[name]}{on}?", lambda v: Words(value_words(v["value"]) or ""), its)


# ---- the questions ----


class Heads(NamedTuple):
    """Those who said one thing, in words: each once, with who said it and when it was said last."""

    words: Words
    last: Said
    devices: list[int]


def told_apart(heads: list[Said], words: list[Words]) -> list[Heads]:
    said: dict[Words, list[Said]] = {}
    for head, its_words in zip(heads, words, strict=True):
        said.setdefault(its_words, []).append(head)
    found = [Heads(w, max(of, key=heads.index), sorted({h.device for h in of})) for w, of in said.items()]
    return sorted(found, key=lambda h: heads.index(h.last))


def called(names: Mapping[str, str], devices: list[int]) -> str:
    """ "laptop", "laptop and your tablet": after "your"."""
    return " and your ".join(names.get(str(d), "other device") for d in devices)


def capital(said: str) -> str:
    return said[:1].upper() + said[1:]


def sentence(found: list[Heads], names: Mapping[str, str], until: str) -> str:
    *first, last = found
    said = [f"Your {called(names, h.devices)} said {h.words.said}." for h in first]
    said.append(f"Your {called(names, last.devices)}, later, said {last.words.said}.")
    return " ".join([*said, until])


def stamp(said: Said) -> str:
    return f"{said.at_ms}:{said.device}"


def key_of(apart: Apart) -> str:
    return json.dumps([apart.tbl, apart.key, apart.part], separators=(",", ":"))


def question(key: str, title: str, why: str, found: list[Heads], labels: list[str]) -> ApartQuestion:
    choices = [ApartChoice(said=stamp(h.last), label=label, text=h.words.text)
               for h, label in zip(found, labels, strict=True)]  # fmt: skip
    return ApartQuestion(key=key, evidence=" ".join(c.said for c in choices), title=title, why=why, choices=choices)


def once_of(step: Step, key: str) -> Row:
    return json.loads(step.stands("items", key).get("once") or "{}")


def title_of(step: Step, key: str) -> str:
    return json.loads(step.stands("items", key).get("title") or "{}").get("title") or "It"


def removed(ctx: Ctx, step: Step, names: Mapping[str, str], apart: Apart) -> ApartQuestion | None:
    """Gone from one, and changed on the other since."""
    if apart.tbl != "items" or once_of(step, apart.key).get("series_id"):
        return None  # a repeat's times come and go with it
    heads = [*apart.others, apart.stands]
    found = told_apart(heads, [Words("changed" if h.said == "1" else "removed") for h in heads])
    first, last = found
    stays = last.words.said == "changed"
    why = (f"Your {called(names, first.devices)} {first.words.said} it. Your {called(names, last.devices)}, later, "
           f"{last.words.said} it. {'It stays' if stays else 'It is gone'} until you say.")  # fmt: skip
    labels = {"removed": "Remove it" if stays else "Leave it out", "changed": "Keep it" if stays else "Bring it back"}
    title = f"Do you still need {title_of(step, apart.key)}?"
    return question(key_of(apart), title, why, found, [labels[h.words.said] for h in found])


def goes_on_as(ctx: Ctx, step: Step, apart: Apart, head: Said) -> dict[str, Any] | None:
    """The repeat another goes on as, from the day it was changed on: made in the same moment as that one was ended."""
    made = ctx.conn.execute("SELECT DISTINCT key FROM in_step WHERE tbl = 'series' AND part = 'rest' AND at_ms = ? AND "
                            "device = ? AND key != ?", [head.at_ms, head.device, apart.key]).fetchall()  # fmt: skip
    rows = [row for (key,) in made if (row := step.row("series", key)) and row["active"]]
    return rows[0] if len(rows) == 1 else None


def repeat_words(ctx: Ctx, row: dict[str, Any]) -> Words:
    template = json.loads(row["template"])
    begins = datetime.fromisoformat(row["dtstart_local"])
    if template.get("when") == "fixed" and template.get("length_min"):
        times = f", {clock_time(begins)}–{clock_time(begins + timedelta(minutes=template['length_min']))}"
    elif row["due_offset_min"] is not None:
        times = f", by {clock_time(datetime.min + timedelta(minutes=row['due_offset_min']))}"
    else:
        times = ""
    return Words(f"{pattern(ctx, row)}{times}")


def repeated_twice(ctx: Ctx, step: Step, names: Mapping[str, str], apart: Apart) -> ApartQuestion | None:
    """One changed on two devices: from a day on, so it goes on as two; or one that hasn't begun, which is still one."""
    heads, now = [*apart.others, apart.stands], step.row("series", apart.key)
    rows = [row for head in heads if (row := goes_on_as(ctx, step, apart, head))]
    if now is None or len(rows) not in (0, len(heads)):
        return None
    if not rows:
        found = told_apart(heads, [repeat_words(ctx, now | json.loads(h.said or "{}")) for h in heads])
        if len(found) == 1:
            return None
        why = sentence(found, names, f"It's {found[-1].words.said} until you say.")
        labels = [h.words.said for h in found]
        return question(key_of(apart), f"When is {template_title(now)}?", why, found, labels)
    found = told_apart(heads, [repeat_words(ctx, row) for row in rows])
    title = template_title(rows[-1])
    if len(found) == 1:  # changed alike in days and times: what else differs, by whose it is
        words = [Words("", repeat_words(ctx, row).said) for row in rows]
        by = by_whose(names, heads, words, "it", "Both are on your calendar")
        return question(key_of(apart), f"Which {title} do you want?", *by)
    why = sentence(found, names, "Both are on your calendar until you say.")
    return question(key_of(apart), f"When is {title}?", why, found, [h.words.said for h in found])


def by_whose(names: Mapping[str, str], heads: list[Said], words: list[Words], what: str, stands: str) -> tuple:
    """Answers too long to say, each by whose it is: "Your laptop's"."""
    found = [Heads(w, h, [h.device]) for w, h in zip(words, heads, strict=True)]
    labels = [f"Your {called(names, [h.device])}'s" for h in heads]
    whose = f"Your {called(names, [h.device for h in heads])} {'both' if len(heads) == 2 else 'all'} changed {what}."
    return f"{whose} {stands.format(labels[-1])} until you say.", found, labels


def of_yours(step: Step, apart: Apart) -> list[Said]:
    """Who said what, of what's yours to say: not a repeat's own times, which go as it does, nor Friday's guesses."""
    heads = [*apart.others, apart.stands]
    if any(h.said is None for h in heads):
        return []
    if apart.tbl == "items" and apart.part != "status" and once_of(step, apart.key).get("series_id"):
        return heads if (step.row("items", apart.key) or {}).get("detached") else []
    return [h for h in heads if not guessed(h)]


def asked(ctx: Ctx, step: Step, names: Mapping[str, str], apart: Apart) -> ApartQuestion | None:
    """One thing said apart, as a question; None when it's nothing you'd know by name, or reads the same."""
    if apart.part == THERE:
        return removed(ctx, step, names, apart)
    if (apart.tbl, apart.part) == ("series", REST):
        return repeated_twice(ctx, step, names, apart)
    heads = of_yours(step, apart)
    values = [json.loads(h.said or "null") for h in heads]
    of = None
    if len(heads) > 1 and apart.tbl == "items":
        row = step.row("items", apart.key) or {}
        values = [row | v for v in values]
        of = of_an_item(ctx, apart.part, title_of(step, apart.key), values)
    elif len(heads) > 1 and apart.tbl == "settings":
        values = [{"value": v} for v in values]
        of = of_a_setting(json.loads(apart.key)[0], apart.part)
    if of is None:
        return None
    words = [of.words(v) for v in values]
    if any(not w.said for w in words):
        what, stands = ("them", "{}, the later, stay") if apart.part == "notes" else ("it", "{}, the later, stands")
        return question(key_of(apart), of.title, *by_whose(names, heads, words, what, stands))
    found = told_apart(heads, words)
    if len(found) == 1:
        return None
    why = sentence(found, names, of.until([h.words for h in found]))
    return question(key_of(apart), of.title, why, found, [capital(h.words.said) for h in found])


@query("apart")
def apart(ctx: Ctx, inp: Empty) -> ApartOut:
    """What two of your devices said of one thing while apart, for the Inbox to ask: the later stands until you say."""
    step, names = Step(ctx.conn, ctx.user_id), kv_get(ctx.conn, DEVICES, {}, ctx.user_id) or {}
    return ApartOut(asked=[q for one in all_apart(step) if (q := asked(ctx, step, names, one))])


def all_apart(step: Step) -> list[Apart]:
    """A repeat ended alike on both goes on as two all the same."""
    repeats = step.twice("series", REST)
    return [*[one for one in step.apart() if (one.tbl, one.part) != ("series", REST)], *repeats]


@command("apart_say", affects_plan=True)
def apart_say(ctx: Ctx, inp: ApartSayInput) -> Changed:
    """You said which: it stands on all your devices, and isn't asked again."""
    step, names = Step(ctx.conn, ctx.user_id), kv_get(ctx.conn, DEVICES, {}, ctx.user_id) or {}
    one = next((a for a in all_apart(step) if key_of(a) == inp.key), None)
    said = one and next((h for h in [*one.others, one.stands] if stamp(h) == inp.said), None)
    shown = one and said and asked(ctx, step, names, one)
    if not (one and said and shown):
        raise FieldError("said", "This was changed since. Look at it again")
    label = next(c.label for c in shown.choices if c.said == inp.said)
    others = [h for h in [*one.others, one.stands] if h != said] if one.tbl == "series" else []
    gone = [row["id"] for h in others if (row := goes_on_as(ctx, step, one, h))]
    for series_id in gone:
        series_delete(ctx, SeriesDeleteInput(id=series_id))
    key = dict(zip(TABLES[one.tbl].key, json.loads(one.key), strict=True))
    with ctx.db.written(one.tbl, key):
        step.decide(one.tbl, one.key, one.part, said.said, ctx.now_utc * 60_000)
    if others and not gone:  # still one repeat, yet to begin: its times are made again as it now goes
        remove_future_occurrences(ctx, key["id"], date.min)
        materialize_series(ctx, key["id"])
    ctx.plan_unchanged = said == one.stands and one.tbl != "series"
    return Changed(message=f"{name_of(step, one) or shown.title.rstrip('?')}: {label}")


def name_of(step: Step, one: Apart) -> str:
    row = step.row(one.tbl, one.key) or {}
    if one.tbl == "settings":
        return capital(SETTINGS[json.loads(one.key)[0]])
    return template_title(row) if one.tbl == "series" and row else row.get("title") or title_of(step, one.key)
