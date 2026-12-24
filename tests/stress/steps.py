"""What people in the crowd do (tests/stress/crowd.py): a step is a command with an input made from the command's own
input model, so a new command joins by itself (23 Dec: only 77 of Friday's 258 commands were ever used by a random or a
simulated test, and most serious faults were in the rest). A field is filled by its name and its type: an `id` from the
rows that command is about, a `due` near now, a title from people's own, odd ones among them. What an input can't
be made for is in LEFT_OUT with the reason, which tests/test_crowd.py holds."""

import json
import random
import types
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel

from friday.commands.all import REGISTRY
from friday.commands.registry import Spec
from friday.core.db import rows
from friday.core.settings import DEFAULTS
from friday.core.time import format_local, parse_utc, to_local
from friday.planner.store import load_settings

OUTSIDE = "asks a service, a mailbox or an account outside this computer"
AI = "asks an AI model, here or elsewhere"
APP = "the app's own business (its keys, versions, windows), nothing planned"
FILES = "reads a file of yours"
LEFT_OUT = {
    **dict.fromkeys((
        "gmail_app_accounts", "gmail_app_set", "google_calendars", "google_client_save", "google_connect",
        "google_connect_cancel", "google_connect_status", "google_remove", "google_tasks_connect",
        "integration_connect", "integration_disconnect", "integration_list_set", "integration_lists",
        "integration_set", "integration_sign_in", "integration_token_page", "mail_app_accounts", "mail_app_forget",
        "mail_app_set", "mail_retry", "source_add", "source_edit", "source_remove", "sync_now", "phone_pair",
    ), OUTSIDE),
    **dict.fromkeys(("ai_check", "ai_key_set", "ai_models", "ask_ai", "ask_claude", "document_add", "document_retry",
                     "local_model_cancel", "local_model_use", "local_models"), AI),
    **dict.fromkeys((
        "update_check", "update_later", "update_start", "update_status", "update_stop", "update_test_invite",
        "update_test_join", "update_test_leave", "whats_new_seen", "token_add", "token_remove", "report",
        "mac_plan_report", "shortcuts_report", "terms_accept", "phone_forget", "phone_link_report", "phone_set",
    ), APP),
    "import_chroma_colors": FILES, "import_personal": FILES,
    "replan": "the plan step does it, as the app's worker does",
    "whatif_ready": "waits for the app's worker, which a story has none of",
}  # fmt: skip

TITLES = [
    "Essay", "Problem set 5", "Lab report", "Reading ch 4", "Laundry", "Groceries", "Gym", "Climbing club", "Lunch",
    "Breakfast", "Study for prelim", "Emails", "Thesis chapter", "Call mom", "Pack lunch", "Nap", "Midterm", "Class",
    "❶ first", "Übung №3", "Lab #3", "a/b & \"c\" 'd' <i>", "日本語の宿題", "🎓", "x" * 300,
]  # fmt: skip
LINES = [
    "essay draft due wed 5pm ~3h", "laundry every week ~2h runs by itself", "gym every mon,wed 7pm 1h",
    "lunch every day 11:30am-2pm 30-45m", "groceries sat", "store run maybe tue-thu ~2h", "read dune open",
    "climbing club every tue 7pm 2h", "problem set every week due fri 5pm ~3h", "water plants every day ~15m",
    "call mom ~20m /errand", "PS6 due thu ~90m one-sitting !4", "dinner every day 6pm-8pm 45m", "❶ essay ~1h",
    "rent every month", "study every other week ~4h", "nap tmrw 2pm 30m", "exam fri 9am 2h",
]  # fmt: skip
RULES = [
    "no work after 10pm", "no work before 9am on weekdays", "deep work in the morning", "keep saturday mornings free",
    "at most 6 hours a day", "finish things a day early", "gym right after class", "climbing club is optional",
    "30 minutes before and after gym", "go easier on wednesday", "never skip lunch", "readings as late as possible",
    "fit tasks to the gaps", "no work between 12pm and 1pm", "no homework or math after 9pm", "work 4-6 hours a day",
]  # fmt: skip
WORDS = {
    "area": ["Physics", "Math", "History", "Home", "Work", "❶"],
    "every": ["day", "week", "mon,wed,fri", "tue and thu", "other week", "weekdays", "month"],
    "range": ["30m", "1h", "12:00-13:30", "15:00-16:00 tue", "day wed", "rest"],
    "feel": ["good", "ok", "bad"],
    "notes": ["", "bring the book", "line one\nline two"],
    "location": ["Library", "Room 101"],
    "color": ["#d97757", "red"],
    "name": ["Easy", "Normal", "Push", "Fall break", "Mine"],
    "template": list(DEFAULTS["templates"]),
    "like": ["Assignment", "Errand", "Reading"],
}
ZONES = ["America/New_York", "Asia/Kolkata", "Australia/Adelaide", "Europe/London", "Pacific/Auckland"]
# Settings a person changes; the rest say where the app runs, whom it asks and how the engine is tuned for these runs.
SETTINGS = ("time", "clock", "planner", "sleep", "daily_cap", "event_kinds", "presets", "short_term_first", "school",
            "sleep_tracking", "meal_tracking", "pace", "notify", "busy", "pointless_late", "fading_late", "sittings",
            "calendar_look", "breaks", "todo_view", "learn", "estimate", "executor")  # fmt: skip

ITEMS = ("SELECT id FROM items i WHERE status = 'todo' AND (series_id IS NULL OR (SELECT count(*) FROM items j "
         "WHERE j.series_id = i.series_id AND j.id < i.id AND j.status = 'todo') < 3) ORDER BY id")  # fmt: skip
ANY_ITEM = "SELECT id FROM items WHERE series_id IS NULL OR status != 'todo' ORDER BY id"
EVENTS = "SELECT id FROM items WHERE when_kind = 'fixed' AND status = 'todo' ORDER BY id LIMIT 60"
ONGOING = "SELECT id FROM series WHERE json_extract(template, '$.amount') = 'target' ORDER BY id"
PROJECTS = "SELECT DISTINCT parent_id AS id FROM items WHERE parent_id IS NOT NULL ORDER BY 1"
DROPPED = "SELECT id FROM items WHERE status = 'dropped' ORDER BY id"
WHOSE = {  # the rows a command's ids are about, by its name and the field; an item still to do when it isn't here
    "area_edit.id": "areas", "undo.command_id": "command_log", "unpin.pin_id": "pins", "lock_keep.pin_ids": "pins",
    "resolve.unlock_pin_ids": "pins", "compare_answer.id": "comparisons", "archived_restore.id": DROPPED,
    "archived_ok.id": DROPPED, "reopen.id": ANY_ITEM, "item.id": ANY_ITEM, "log_list.item_id": ANY_ITEM,
    "ongoing_set.id": ONGOING, "ongoing_delete.id": ONGOING, "suggestion_accept.id": "suggestions",
    "suggestion_reject.id": "suggestions", "suggestion_restore.id": "suggestions", "mac_written.id": "event_writes",
    "mac_write_start.id": "event_writes",
    "suggestion_effect.id": "suggestions", "reminder_written.id": "source_writes", "template_save.project_id": PROJECTS,
    "reorder.parent_id": PROJECTS, "learn_apply.version": "learned_profile", "learn_reject.version": "learned_profile",
    "sitting_edit.id": "progress_item", "sitting_delete.id": "progress_item",
    **dict.fromkeys(("event_calendar.id", "event_category.id", "event_choice.id", "event_hold.id", "event_keep.id"),
                    EVENTS),
    **dict.fromkeys(("project_archive.id", "project_delete.id", "project_unarchive.id", "project_set.id"), PROJECTS),
    **{f"{n}.id": "series" for n in ("series_delete", "series_edit", "series_end", "series_resume", "series_spacing",
                                     "series_stop")},
    **{f"{n}.id": "meals" for n in ("meal_edit", "meal_remove")},
    **{f"{n}.id": "naps" for n in ("nap_edit", "nap_remove")},
    **{f"{n}.id": "sleep_marks" for n in ("sleep_mark_edit", "sleep_mark_remove")},
    **{f"{n}.id": "vacations" for n in ("vacation_edit", "vacation_delete")},
}  # fmt: skip
# A name or key a command takes from what a page shows: the query, then where its answers are.
SHOWN: dict[str, tuple[str, Callable[[Any], list[str]]]] = {
    "rule_edit.name": ("rules", lambda r: [x["name"] for x in r]),
    "rule_set.name": ("rules", lambda r: [x["name"] for x in r]),
    "rule_remove.name": ("rules", lambda r: [x["name"] for x in r]),
    "rule_win.winner": ("rules", lambda r: [x["name"] for x in r]),
    "rule_win.loser": ("rules", lambda r: [x["name"] for x in r]),
    "rule_why.name": ("rules", lambda r: [x["name"] for x in r]),
    "rule_clash.name": ("rules", lambda r: [x["name"] for x in r]),
    "conflict_resolve.key": ("inbox", lambda r: found_in(r, "key")),
    "conflict_resolve.option": ("inbox", lambda r: found_in(r.get("conflicts", r), "id")),
    "break_suggestion.key": ("inbox", lambda r: found_in(r, "key")),
    "batch_accept.batch": ("inbox", lambda r: found_in(r, "batch")),
    "repeats_leave_out.batch": ("calendar_repeats", lambda r: found_in(r, "batch")),
    "proposal_answer.name": ("questions", lambda r: found_in(r, "name")),
    "settle.block_key": ("review", lambda r: found_in(r, "key")),
    "why.key": ("review", lambda r: found_in(r, "key")),
    "why_not.key": ("review", lambda r: found_in(r, "key")),
    "calendar_set.id": ("mac_calendars", lambda r: found_in(r, "id")),
    "event_calendar.calendar": ("mac_calendars", lambda r: found_in(r, "id")),
    "category_merge.name": ("areas", lambda r: found_in(r, "name")),
    "category_merge.into": ("areas", lambda r: found_in(r, "name")),
    "kind_remove.name": ("settings", lambda r: list(r["presets"])),
    "kind_remove.move_to": ("settings", lambda r: list(r["presets"])),
}


def found_in(answer: Any, key: str) -> list[str]:
    """Every string under `key` anywhere in a query's answer."""
    if isinstance(answer, dict):
        own = [answer[key]] if isinstance(answer.get(key), str) else []
        return own + [s for v in answer.values() for s in found_in(v, key)]
    return [s for v in answer for s in found_in(v, key)] if isinstance(answer, list) else []


def made_up(name: str) -> bool:
    """Whether a life may have this command."""
    return name in REGISTRY and name not in LEFT_OUT


class NothingThere(Exception):
    """There is nothing this command could be about."""


class Maker:
    """Makes the input of a command for the Friday a person has now. `ask` runs a query on it; `now` is its clock."""

    def __init__(self, rng: random.Random, ask: Callable[..., Any]) -> None:
        self.rng, self.ask = rng, ask
        self.conn: Any = None
        self.now, self.tz = 0, "America/New_York"
        self.mac: list[dict[str, Any]] = []  # what this person's Mac calendars have

    def input(self, name: str) -> dict[str, Any]:
        usual = getattr(self, f"make_{name}", None)
        if usual is not None and self.rng.random() < 0.9:
            return usual()
        return self.filled(REGISTRY[name])

    # --- by a command's form ---

    def filled(self, spec: Spec) -> dict[str, Any]:
        return self.model(spec.input_type, spec.name, 0.25 if len(spec.input_type.model_fields) < 12 else 0.08)

    def model(self, form: type[BaseModel], path: str, some: float) -> dict[str, Any]:
        """Every field it must have, and some of those it may: a start with its end, an end with its start."""
        chosen = {n for n, f in form.model_fields.items() if f.is_required() or self.rng.random() < some}
        for a, b in (("start", "end"), ("new_start", "new_end")):
            if chosen & {a, b} and {a, b} <= set(form.model_fields):
                chosen |= {a, b}
        out: dict[str, Any] = {}
        for name in form.model_fields:
            if name in chosen:
                field = form.model_fields[name]
                is_day = field.annotation is str and any("day" in repr(m) for m in field.metadata)
                is_time = any(getattr(m, "pattern", None) == r"^\d{2}:\d{2}$" for m in field.metadata)
                out[name] = (self.day().isoformat() if is_day else self.words(path, "bedtime", out) if is_time
                             else within(self.value(f"{path}.{name}", name, field.annotation, out),
                                         field.metadata))  # fmt: skip
        return {k: v for k, v in out.items() if v is not None}

    def value(self, path: str, name: str, kind: Any, sofar: dict[str, Any]) -> Any:
        rng = self.rng
        origin = get_origin(kind)
        if origin in (Union, types.UnionType):
            return self.value(path, name, next(k for k in get_args(kind) if k is not type(None)), sofar)
        if origin is Literal:
            return rng.choice(get_args(kind))
        if origin is list:
            (inner,) = get_args(kind)
            return [self.value(path, name, inner, sofar) for _ in range(rng.choice([1, 1, 2, 3]))]
        if origin is dict:
            return {}
        if origin is not None and hasattr(kind, "__metadata__"):  # Annotated: a day, checked
            return self.day().isoformat()
        if isinstance(kind, type) and issubclass(kind, BaseModel):
            return self.model(kind, path, 0.3)
        if kind is bool:
            return rng.random() < 0.5
        if kind is date:
            earlier = sofar.get("start")
            return (date.fromisoformat(earlier) + timedelta(days=rng.randrange(0, 5)) if name == "end" and earlier
                    else self.day()).isoformat()  # fmt: skip
        if kind is int:
            return self.number(path, name)
        if kind is float:
            return rng.choice([0, 0.25, 0.5, 0.9, 1, 2, 4.5, 8])
        return self.words(path, name, sofar)

    def number(self, path: str, name: str) -> Any:
        if name in ("id", "ids", "keep", "drop") or name.endswith(("_id", "_ids")) or path in WHOSE or name == "after":
            return self.row_of(path)
        if name.endswith(("_min", "minutes")) or name == "duration_min":
            return self.rng.choice([5, 15, 30, 45, 50, 60, 90, 120, 240, 600])
        return self.rng.randrange(0, 6)

    def row_of(self, path: str) -> int:
        """The id of a row this command is about; now and then one there isn't."""
        whose = WHOSE.get(path, ITEMS)
        if whose == "progress_item":
            whose = "SELECT DISTINCT item_id AS id FROM progress WHERE item_id IS NOT NULL ORDER BY 1"
        sql = whose if " " in whose else f"SELECT rowid AS id FROM {whose} ORDER BY rowid DESC LIMIT 12"
        if whose == "learned_profile":
            sql = "SELECT version AS id FROM learned_profile ORDER BY 1"
        ids = [r["id"] for r in rows(self.conn, sql)]
        if self.rng.random() < 0.02:
            return 987654
        if not ids:
            raise NothingThere(path)
        return self.rng.choice(ids)

    def words(self, path: str, name: str, sofar: dict[str, Any]) -> Any:
        if path in SHOWN:
            query, where = SHOWN[path]
            found = sorted(set(where(self.ask(query))))
            if not found:
                raise NothingThere(path)
            return self.rng.choice(found)
        if name in ("start", "at", "due", "release", "until", "last", "paused_until", "new_start", "from_start",
                    "from_end", "since"):  # fmt: skip
            return self.moment()
        if name in ("end", "new_end"):
            start = sofar.get("start" if name == "end" else "new_start") or self.moment()
            return self.after(start, self.rng.choice([15, 30, 60, 90, 180]))
        if name in ("date", "from_date", "start_date", "week"):
            return self.day().isoformat()
        if name in ("bedtime", "wake") or name.endswith(("bedtime", "wake")):
            return self.rng.choice(
                ["22:00", "23:30", "00:30", "01:30"] if "bed" in name else ["06:00", "07:30", "10:00"]
            )
        if name in ("title", "titles", "message", "note", "said"):
            return self.rng.choice(TITLES)
        if name == "preset" or name == "kind":
            return self.rng.choice(sorted(load_settings(self.conn)["presets"]))
        if name == "text":
            return self.rng.choice(RULES if path.startswith("rule") else LINES)
        if name in ("tags", "area", "first", "then", "into"):
            return self.rng.choice(WORDS["area"])
        return self.rng.choice(WORDS.get(name, WORDS["notes"]))

    def moment(self, days: tuple[int, int] = (-1, 9)) -> str:
        day = self.day(days)
        quarter = self.rng.randrange(8 * 4, 22 * 4) if self.rng.random() < 0.85 else self.rng.randrange(0, 24 * 4)
        return f"{day}T{quarter // 4:02d}:{quarter % 4 * 15:02d}"

    def day(self, days: tuple[int, int] = (-1, 9)) -> date:
        return to_local(self.now, self.tz).date() + timedelta(days=self.rng.randrange(*days))

    @staticmethod
    def after(start: str, minutes: int) -> str:
        return format_local(datetime.fromisoformat(start) + timedelta(minutes=minutes))

    # --- what people usually do, where a form alone would mostly be refused ---

    def make_add(self) -> dict[str, Any]:
        rng = self.rng
        kind = rng.choice(["line", "todo", "todo", "todo", "event", "side", "step", "project"])
        if kind == "line":
            return {"text": rng.choice(LINES)}
        out: dict[str, Any] = {"title": rng.choice(TITLES)}
        if rng.random() < 0.4:
            out["area"] = rng.choice(WORDS["area"])
        if kind == "event":
            start = self.moment()
            end = self.after(start, rng.choice([30, 50, 75, 120]))
            return out | {"when": "fixed", "start": start, "end": end}
        if kind == "side":
            return out | {"preset": rng.choice(["Side project", "Maybe", "Goal"])}
        if kind == "project":
            return out | {"preset": "Project", "due": self.moment((2, 16))}
        parents = [r["id"] for r in rows(self.conn, "SELECT id FROM items WHERE preset = 'Project' AND "
                                                    "status = 'todo' ORDER BY id")]  # fmt: skip
        if kind == "step" and parents:
            out["parent_id"] = rng.choice(parents)
        if rng.random() < 0.85:
            out["duration_min"] = rng.choice([15, 30, 45, 60, 90, 120, 180, 360])
        if rng.random() < 0.7:
            out["due"] = self.moment((0, 10))
        for name, choices in (("firmness", ["hard", "soft", "none"]), ("importance", [1, 3, 5]),
                              ("shape", ["split", "one_sitting"]), ("energy", ["deep", "light"]),
                              ("preset", ["Assignment", "Reading", "Errand", "Exam prep", "Habit"])):  # fmt: skip
            if rng.random() < 0.2:
                out[name] = rng.choice(choices)
        return out

    def make_edit(self) -> dict[str, Any]:
        """One or two things of an item, as its page changes them."""
        form = REGISTRY["edit"].input_type.model_fields
        names = self.rng.sample([n for n in form if n not in ("id", "start", "end")], self.rng.choice([1, 1, 2]))
        out: dict[str, Any] = {"id": self.row_of("edit.id")}
        for name in names:
            out[name] = self.value(f"edit.{name}", name, form[name].annotation, out)
        return {k: v for k, v in out.items() if v is not None}

    def make_series_add(self) -> dict[str, Any]:
        out: dict[str, Any] = {"title": self.rng.choice(TITLES), "every": self.rng.choice(WORDS["every"])}
        if self.rng.random() < 0.4:
            start = self.moment((0, 7))
            return out | {"when": "fixed", "start": start, "end": self.after(start, self.rng.choice([30, 75]))}
        return out | {"duration_min": self.rng.choice([15, 45, 120])}

    def make_ongoing_add(self) -> dict[str, Any]:
        return {"title": self.rng.choice(TITLES), "hours_per_week": self.rng.choice([1, 2, 4, 8])}

    def make_setup_save(self) -> dict[str, Any]:
        out = self.filled(REGISTRY["setup_save"])
        normal = self.rng.choice([2, 4, 6.5])
        return out | {"normal_hours": normal, "most_hours": normal + self.rng.choice([0, 3])}

    def one_of(self, sql: str) -> dict[str, Any]:
        found = rows(self.conn, sql)
        if not found:
            raise NothingThere(sql)
        return self.rng.choice(found)

    def make_unpin(self) -> dict[str, Any]:
        pin = self.one_of("SELECT id AS pin_id, item_id AS id FROM pins ORDER BY id")
        return pin if self.rng.random() < 0.5 else {"id": pin["id"]}

    def make_undepend(self) -> dict[str, Any]:
        return self.one_of("SELECT item_id, depends_on_id FROM dependencies ORDER BY id")

    def make_step_any_time(self) -> dict[str, Any]:
        step = self.one_of("SELECT id FROM items WHERE parent_id IS NOT NULL AND status = 'todo' ORDER BY id")
        return step | {"any_time": self.rng.random() < 0.5}

    def make_step_waits(self) -> dict[str, Any]:
        step = self.one_of(
            "SELECT id, parent_id FROM items WHERE parent_id IS NOT NULL AND status = 'todo' ORDER BY id"
        )
        above = rows(self.conn, f"SELECT id FROM items WHERE parent_id = {step['parent_id']} AND id < {step['id']} "
                              "ORDER BY id")  # fmt: skip
        return {"id": step["id"], "after": [o["id"] for o in above if self.rng.random() < 0.5]}

    def make_vacation_tick(self) -> dict[str, Any]:
        """Something off the list of a break's day, as the page shows it."""
        day = self.one_of("SELECT start_date FROM vacations ORDER BY id")["start_date"]
        listed = [i["item_id"] for i in self.ask("vacation_day", date=day)["items"]] or [self.row_of("done.id")]
        return {"date": day, "item_id": self.rng.choice(listed), "ticked": self.rng.random() < 0.8}

    def make_log(self) -> dict[str, Any]:
        """Time worked earlier today or yesterday."""
        start = format_local(to_local(self.now // 15 * 15 - self.rng.randrange(2, 90) * 15, self.tz))
        out = {"start": start, "end": self.after(start, self.rng.choice([15, 30, 60]))}
        return out | ({"id": self.row_of("log.id")} if self.rng.random() < 0.8 else {"title": "Reading"})

    def make_meal_log(self) -> dict[str, Any]:
        kinds = ["breakfast", "lunch", "dinner", "snack"]
        return {"kind": self.rng.choice(kinds)} | {k: v for k, v in self.make_log().items() if k in ("start", "end")}

    def make_nap_log(self) -> dict[str, Any]:
        return {k: v for k, v in self.make_log().items() if k in ("start", "end")}

    def tapped(self) -> dict[str, Any]:
        """A button pressed now, or a little while ago (the phone's, arriving late)."""
        if self.rng.random() < 0.7:
            return {}
        return {"at": format_local(to_local(self.now - self.rng.choice([1, 5, 20, 90]), self.tz))}

    def make_start(self) -> dict[str, Any]:
        return {"id": self.row_of("start.id")} | self.tapped()

    def make_stop(self) -> dict[str, Any]:
        return {"done": self.rng.random() < 0.3} | self.tapped()

    def make_meal_start(self) -> dict[str, Any]:
        return {"kind": self.rng.choice(["breakfast", "lunch", "dinner", "snack"])} | self.tapped()

    def make_meal_end(self) -> dict[str, Any]:
        return self.tapped()

    def make_sleep_mark(self) -> dict[str, Any]:
        return {"kind": self.rng.choice(["done", "bed", "up", "ready"])} | self.tapped()

    make_nap_start = make_nap_end = make_meal_end

    def make_sitting(self) -> dict[str, Any]:
        """One stretch of timed work, as the item's page lists it."""
        found = rows(self.conn, "SELECT item_id, start_utc, end_utc FROM progress WHERE start_utc IS NOT NULL AND "
                                "end_utc IS NOT NULL AND item_id IS NOT NULL ORDER BY id")  # fmt: skip
        if not found:
            raise NothingThere("a sitting")
        one = self.rng.choice(found)
        start, end = (format_local(to_local(parse_utc(one[k]), self.tz)) for k in ("start_utc", "end_utc"))
        return {"id": one["item_id"], "start": start, "end": end}

    make_sitting_delete = make_sitting

    def make_sitting_edit(self) -> dict[str, Any]:
        one = self.make_sitting()
        return one | {"new_start": self.after(one["start"], self.rng.choice([-30, -5, 0, 10])),
                      "new_end": self.after(one["end"], self.rng.choice([-5, 0, 15, 60]))}  # fmt: skip

    def make_settings_set(self) -> dict[str, Any]:
        """A setting as it is, with one thing in it changed."""
        settings = load_settings(self.conn)
        key = self.rng.choice([k for k in SETTINGS if k in settings])
        whole = json.loads(json.dumps(self.ask("settings")[key]))
        spots = list(leaves(whole))
        if not spots:
            return {"key": key, "value": whole}
        *way, last = self.rng.choice(spots)
        if not way and last is None:
            return {"key": key, "value": self.other(key, whole)}
        inside = whole
        for part in way:
            inside = inside[part]
        inside[last] = self.other(str(last), inside[last])
        return {"key": key, "value": whole}

    def other(self, name: str, value: Any) -> Any:
        rng = self.rng
        if name == "timezone":
            return rng.choice(ZONES)
        if isinstance(value, bool):
            return not value
        if isinstance(value, int | float):
            return rng.choice([0, 1, value + 1, max(0, value - 1), value * 2])
        if name == "week_start":
            return rng.choice(["mon", "sun"])
        if isinstance(value, str) and len(value) == 5 and value[2] == ":":
            return rng.choice(["00:00", "04:00", "06:30", "11:00", "19:00", "22:15", "23:45"])
        return value

    def make_whatif_keep(self) -> dict[str, Any]:
        names = [self.rng.choice(["add", "edit", "drop", "skip", "pin"]) for _ in range(self.rng.choice([1, 2]))]
        return {"changes": [{"command": n, "input": self.input(n)} for n in names]}

    def make_whatif_shove(self) -> dict[str, Any]:
        decision = self.rng.choice(["ask", "keep_must_dos"])
        return self.make_whatif_keep() | {"range": self.rng.choice(WORDS["range"]), "decision": decision}

    def make_whatif(self) -> dict[str, Any]:
        start = self.day((0, 1))
        return self.make_whatif_keep() | {"start": f"{start}T00:00", "end": f"{start + timedelta(days=7)}T00:00"}

    def make_fit(self) -> dict[str, Any]:
        return {"command": "add", "input": self.make_add()}

    def make_plan(self) -> dict[str, Any]:
        start = self.day((-3, 6))
        return {"start": f"{start}T00:00", "end": f"{start + timedelta(days=self.rng.choice([1, 7, 30]))}T00:00"}

    def make_mac_sync(self) -> dict[str, Any]:
        """The Mac app's report of its calendars: what it had, with a few events new, moved, renamed or gone."""
        rng, day = self.rng, self.day((0, 1))
        for _ in range(rng.choice([0, 1, 2, 4])):
            start = datetime.fromisoformat(self.moment((0, 12)))
            end = start + timedelta(minutes=rng.choice([30, 60, 90]))
            self.mac.append({"id": f"ev{rng.randrange(10**8)}", "calendar": rng.choice(["home", "work"]),
                             "title": rng.choice(TITLES), "start": f"{start.isoformat()}-04:00",
                             "end": f"{end.isoformat()}-04:00"})  # fmt: skip
        if self.mac and rng.random() < 0.4:
            moved = datetime.fromisoformat(self.moment((0, 12)))
            end = moved + timedelta(minutes=45)
            rng.choice(self.mac).update(start=f"{moved.isoformat()}-04:00", end=f"{end.isoformat()}-04:00")
        if self.mac and rng.random() < 0.3:
            rng.choice(self.mac)["title"] = rng.choice(TITLES)
        if self.mac and rng.random() < 0.3:
            self.mac.remove(rng.choice(self.mac))
        calendars = [{"id": c, "name": c.title(), "account": "iCloud", "type": "caldav", "writable": True}
                     for c in ("home", "work") if rng.random() < 0.97]  # fmt: skip
        there = {c["id"] for c in calendars}
        return {"calendars": calendars, "events": [dict(e) for e in self.mac if e["calendar"] in there],
                "since": f"{day - timedelta(days=14)}T00:00:00-04:00",
                "until": f"{day + timedelta(days=60)}T00:00:00-04:00"}  # fmt: skip

    def make_reminders_sync(self) -> dict[str, Any]:
        lists = [{"id": "l1", "title": "Reminders"}]
        found: list[dict[str, Any]] = []
        for n in range(self.rng.choice([0, 1, 3])):
            found.append({"id": f"r{n}", "title": self.rng.choice(TITLES), "list": "Reminders", "list_id": "l1",
                          "completed": self.rng.random() < 0.2})  # fmt: skip
            if self.rng.random() < 0.5:
                found[-1]["due"] = self.moment((0, 9))
        return {"kind": "reminders", "reminders": found, "lists": lists}


def within(value: Any, limits: list[Any]) -> Any:
    """A number brought inside what its field allows (but 0 and the absurd one, tried as they are)."""
    if isinstance(value, bool) or not isinstance(value, int | float) or value in (0, 987654):
        return value
    for limit in limits:
        low, high = getattr(limit, "ge", getattr(limit, "gt", None)), getattr(limit, "le", getattr(limit, "lt", None))
        value = max(value, low) if low is not None else value
        value = min(value, high) if high is not None else value
    return value


def leaves(value: Any, way: tuple[Any, ...] = ()) -> Any:
    """The places in a setting where one number, word or switch is, by their way there; (None,) for a bare one."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from leaves(v, (*way, k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from leaves(v, (*way, i))
    elif value is not None:
        yield way or (None,)
