"""Every mutating command applies, previews without a trace, undoes to the same rows, refuses a stale undo, and
returns its stored result for a repeated idempotency key (DESIGN §9.2, §24.1)."""

import json
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from friday.commands import registry
from friday.commands.all import REGISTRY
from friday.commands.registry import tried, tried_many
from friday.core.db import connect
from friday.core.items import FieldError
from friday.core.numbers import begin
from friday.core.time import parse_local, to_utc
from friday.devices.changes import Said, Step
from friday.planner.service import replan
from tests.commands.helpers import MONDAY_9, TZ, App, new_app

# Tables a command's undo doesn't restore: the log itself, the plan generation, and derived plans.
DERIVED = {"command_log", "kv", "plans", "blocks", "users", "sqlite_sequence"}
DERIVED |= {"in_step", "touched", "numbered"}  # what your devices were told, which an undo adds to
KV_STATE = {
    "event_calendar",  # an event kept only in Friday is listed in kv: moved onto a calendar, it leaves the list
    "sleep_skip",
    "archived_ok",  # the Inbox's notes of work archived at its due are kept in kv
    "archived_restore",
    "step_any_time",  # a project's steps done any time are kept in kv
    "step_waits",  # what a project's steps wait for, picked, is kept in kv
    "go_on_without",
    "ongoing_add",  # an ongoing project's options are kept in kv
    "ongoing_set",
    "ongoing_delete",
    "project_archive",  # the steps archiving put away, kept in kv
    "project_unarchive",
    "project_set",  # a project's pace, kept in kv
    "phone_forget",  # paired phones are kept in kv
    "not_duplicates",  # kept in kv
    "review_again",
    "reviewed",
    "import_chroma_colors",  # the colors, kept in kv
    "event_category",  # the categories you chose, kept in kv
    "report",  # the last 50 reports, kept in kv
    "stuck",  # the latest friction, kept in kv
    "rule_win",
    "learn_module",
    "sync_now",
    "token_remove",
    "week_note",
    "reorder",
    "rule_add",
    "event_going",
    "event_keep",  # the optional events you're going to, kept in kv
    "event_hold",  # the events whose time is for a task, kept in kv
    "lock_keep",  # the locks you kept, kept in kv
    "ask_later",  # the questions you said Not now to, kept in kv
    "late_accept",  # the lateness you accepted, kept in kv
}  # commands whose whole effect is in kv, which other commands only use for counters


def state(app: App) -> dict[str, list[dict[str, Any]]]:
    tables = [r["name"] for r in app.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return {t: app.table(t) for t in sorted(tables) if t not in DERIVED}


def essay(app: App) -> int:
    return app.do("add", text="essay due wed 5pm ~2h")["item"]["id"]


def chore(app: App) -> int:
    return app.do("add", text="laundry ~1h")["item"]["id"]


def slept(app: App) -> int:
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    app.do("sleep_mark", kind="up")
    return app.do("sleep")["nights"][0]["up_id"]


def napped(app: App) -> int:
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    app.do("nap_log", start="2026-10-18T15:00", end="2026-10-18T15:30")
    return app.do("sleep")["naps"][0]["id"]


def eating(app: App) -> int:
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("meal_log", kind="breakfast", start="2026-10-19T07:40", end="2026-10-19T08:00")
    return app.do("meals")["days"][0]["meals"][0]["id"]


def longer_lunches(app: App) -> dict[str, Any]:
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("series_add", title="Lunch", preset="Routine", every="day", release_offset_min=450, due_offset_min=630,
           min_min=15, ideal_min=15, max_min=15)  # fmt: skip
    for day in range(12, 19):
        app.do("meal_log", kind="lunch", start=f"2026-10-{day}T12:00", end=f"2026-10-{day}T12:45")
    return {"kind": "lunch"}


def late_lunches(app: App) -> dict[str, Any]:
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("series_add", title="Lunch", preset="Routine", every="day", release_offset_min=450, due_offset_min=630,
           min_min=15, ideal_min=15, max_min=15)  # fmt: skip
    for day in range(12, 19):  # 11:30am to 2:30pm planned, eaten at 1:45
        app.do("meal_log", kind="lunch", start=f"2026-10-{day}T13:45", end=f"2026-10-{day}T14:15")
    return {"kind": "lunch"}


def breakfasts(app: App) -> dict[str, Any]:
    app.do("settings_set", key="meal_tracking", value={"on": True})
    for day in range(12, 19):
        app.do("meal_log", kind="breakfast", start=f"2026-10-{day}T08:00", end=f"2026-10-{day}T08:15")
    return {"kind": "breakfast", "plan": True}


def gym(app: App) -> dict[str, Any]:
    return app.do("add", text="gym every mon,wed ~1h")


def guitar(app: App) -> int:
    """An ongoing project, three hours a week (commands/ongoing.py)."""
    return app.do("ongoing_add", title="Guitar", hours_per_week=3)["id"]


def poster(app: App, archived: bool = False) -> int:
    """A project with two steps, archived or not (commands/archive.py)."""
    project = app.do("add", title="Poster", preset="Project", due="2026-10-30T17:00", duration_min=240)["item"]["id"]
    for step in ("Design", "Print"):
        app.do("add", title=step, parent_id=project, duration_min=60)
    if archived:
        app.do("project_archive", id=project)
    return project


def planned(app: App) -> int:
    item_id = essay(app)
    replan(app.conn, app.now_utc)
    return item_id


def occurrence(app: App) -> int:
    series_id = gym(app)["series_id"]
    return app.conn.execute("SELECT id FROM items WHERE series_id = ? ORDER BY id LIMIT 1", [series_id]).fetchone()[0]


def a_shove(app: App) -> dict[str, Any]:
    app.do("shove", range="30m")
    return {}


def a_step_waited_for(app: App) -> int:
    project = essay(app)
    outline = app.do("add", text="outline ~1h", parent_id=project)["item"]["id"]
    app.do("add", text="draft ~2h", parent_id=project)
    return outline


def a_pin(app: App) -> int:
    item_id = chore(app)
    app.do("pin", id=item_id, start="2026-10-19T15:00")
    return item_id


def reopen_sample(app: App) -> dict[str, Any]:
    item_id = essay(app)
    app.do("done", id=item_id)
    return {"id": item_id}


def archived_sample(app: App) -> dict[str, Any]:
    """Exam prep archived once its due passed (commands/pointless.py), its note in the Inbox."""
    from friday.commands.pointless import archive_pointless  # noqa: PLC0415

    prep = app.do("add", title="Old prep", preset="Exam prep", due="2026-10-18T19:00", duration_min=60)["item"]["id"]
    archive_pointless(app.conn, app.now_utc)
    return {"id": prep}


def undepend_sample(app: App) -> dict[str, Any]:
    a, b = essay(app), chore(app)
    app.do("depend", item_id=a, depends_on_id=b)
    return {"item_id": a, "depends_on_id": b}


def add_sample(app: App) -> dict[str, Any]:
    return {"text": f"PS5 #cs due tue 5pm ~3h after:T{chore(app)}"}


def review_sample(app: App) -> dict[str, Any]:
    planned(app)
    app.at("2026-10-19T18:00")
    return {"entries": []}


def started_at_sample(app: App) -> dict[str, Any]:
    app.do("start", id=chore(app))
    app.at("2026-10-19T09:40")
    return {"at": "2026-10-19T09:15"}  # pressed Start a quarter hour before beginning


def stop_sample(app: App) -> dict[str, Any]:
    app.do("start", id=chore(app))
    app.at("2026-10-19T09:40")
    return {"done": True}


def unsent_event(app: App) -> dict[str, Any]:
    """An event made before a calendar was chosen for new events, then one chosen: the Mac's Gmail calendar."""
    from tests.sync.test_mac_calendars import GMAIL, SINCE, UNTIL

    app.do("mac_sync", calendars=[GMAIL], events=[], since=SINCE, until=UNTIL)
    app.do("add", title="Gym", when="fixed", start="2026-10-20T07:30", end="2026-10-20T09:00")
    app.do("settings_set", key="gcal", value={"new_events_to": "gmail-cal"})
    return {}


def timed(app: App) -> dict[str, Any]:
    """A sitting timed 9:00 to 9:40 on the chore, as the calendar shows it."""
    item = chore(app)
    app.do("start", id=item)
    app.at("2026-10-19T09:40")
    app.do("stop")
    return {"id": item, "start": "2026-10-19T09:00", "end": "2026-10-19T09:40"}


def materialize_sample(app: App) -> dict[str, Any]:
    gym(app)
    app.at("2026-10-26T09:00")
    return {}


def close_day_sample(app: App) -> dict[str, Any]:
    app.do("pin", id=essay(app), start="2026-10-19T10:00", kind="locked")
    replan(app.conn, app.now_utc)
    app.at("2026-10-20T09:00")
    return {}


def settle_sample(app: App) -> dict[str, Any]:
    item = chore(app)
    app.do("pin", id=item, start="2026-10-19T10:00", kind="locked")
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T12:00")
    key = next(b["key"] for b in app.do("review")["blocks"] if b["item_id"] == item)
    return {"block_key": key, "status": "not_done"}


def review_task_sample(app: App) -> dict[str, Any]:
    item = chore(app)
    app.do("pin", id=item, start="2026-10-19T10:00", kind="locked")
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T12:00")
    return {"item_id": item, "status": "not_done"}


def a_lock(app: App) -> int:
    item = chore(app)
    app.do("pin", id=item, start="2026-10-19T10:00", kind="locked")
    replan(app.conn, app.now_utc)
    return int(app.table("pins")[-1]["id"])


def in_report(app: App, path: str, value: str) -> None:
    """The current plan's report, saying `value` at `path`: the planner's verdict, without a scene to cause it."""
    app.conn.execute("UPDATE plans SET report = json_set(report, ?, json(?)) WHERE status = 'current'", [path, value])


def lock_keep_sample(app: App) -> dict[str, Any]:
    pin = a_lock(app)
    conflict = {"pin_id": pin, "item_id": 1, "title": "laundry", "start": "2026-10-19T14:00Z", "extra_late_hours": 2}
    in_report(app, "$.conflicts", json.dumps([conflict]))
    return {"pin_ids": [pin]}


def late_accept_sample(app: App) -> dict[str, Any]:
    item = essay(app)
    replan(app.conn, app.now_utc)
    in_report(app, "$.late_hours", f'{{"{item}": 2.5}}')
    return {"item_ids": [item]}


def said_apart(app: App) -> dict[str, Any]:
    """A to-do named here and on your phone while neither had heard of the other's."""
    begin(app.conn, 7)
    step, now = Step(app.conn), app.now_utc * 60_000
    step.watch()
    item = essay(app)
    step.say(now)
    app.do("edit", id=item, title="History essay")
    step.say(now + 1)
    step.hear([Said("items", f"[{item}]", "title", now + 2, 8, '{"title":"Essay on Hume"}', {"7": now})], now + 3)
    (asked,) = app.do("apart")["asked"]
    return {"key": asked["key"], "said": asked["choices"][0]["said"]}


def compare_sample(app: App) -> dict[str, Any]:
    app.conn.execute(
        "INSERT INTO comparisons (asked_utc, plan_a, plan_b, features_a, features_b, source, dials) "
        "VALUES ('2026-10-19T13:00Z', '{}', '{}', '{}', '{}', 'question', '{}')"
    )
    return {"id": 1, "answer": "a"}


def profile_row(app: App, status: str) -> int:
    app.conn.execute(
        "INSERT INTO learned_profile (version, created_utc, theta, proposals, wall_decisions, evidence, status) "
        "VALUES (1, 'x', '{}', ?, ?, '{}', ?)",
        [
            '{"pending": "fri_sat:late:any", "accepted": [], "refused": []}',
            '{"pending": null, "decided": {}}',
            status,
        ],
    )
    return 1


def proposal_sample(app: App) -> dict[str, Any]:
    profile_row(app, "suggested")
    return {"kind": "rule", "name": "fri_sat:late:any", "yes": True}


def learn_module_sample(app: App) -> dict[str, Any]:
    app.conn.execute("INSERT INTO kv (key, value) VALUES ('learned_energy', '{\"prices\": [], \"observations\": 0}')")
    return {"module": "energy", "use": True}


def a_source(app: App) -> int:
    app.do("source_add", name="Canvas", url="https://example.edu/feed.ics")
    return app.table("sources")[0]["id"]


def a_suggestion(app: App, batch: str | None = None) -> int:
    source = a_source(app)
    app.conn.execute(
        "INSERT INTO raw_inputs (source_id, external_id, received_utc, content_hash, content) "
        "VALUES (?, 'e', '2026-10-19T13:00Z', 'h', 'x')",
        [source],
    )
    cursor = app.conn.execute(
        "INSERT INTO suggestions (raw_input_id, batch, command, input, created_utc) VALUES (1, ?, 'add', ?, ?)",
        [batch, '{"title": "PS1", "preset": "Assignment", "due": "2026-10-23T17:00"}', "2026-10-19T13:00Z"],
    )
    return int(cursor.lastrowid or 0)


def set_aside(app: App) -> int:
    """A suggestion the inbox set aside as what you have already (commands/duplicates.py)."""
    sid = a_suggestion(app)
    app.conn.execute("UPDATE suggestions SET status = 'superseded' WHERE id = ?", [sid])
    return sid


def a_batch(app: App) -> str:
    a_suggestion(app, "syllabus 1")
    return "syllabus 1"


def a_skipped_mail(app: App) -> int:
    app.do("settings_set", key="gmail", value={"enabled": True})  # off, nothing would fetch it (23 Dec, the audit)
    source = app.conn.execute("INSERT INTO sources (user_id, kind, name) VALUES (1, 'gmail', 'Gmail')").lastrowid
    return int(
        app.conn.execute(
            "INSERT INTO raw_inputs (user_id, source_id, external_id, received_utc, content_hash, content, status) "
            "VALUES (1, ?, 'm1', '2026-10-19T12:00Z', 'h', 'From: a@b.c', 'ignored')",
            [source],
        ).lastrowid
        or 0
    )


def a_waiting_repeat(app: App) -> str:
    source = app.conn.execute("INSERT INTO sources (user_id, kind, name) VALUES (1, 'gcal', 'School')").lastrowid
    raw = app.conn.execute(
        "INSERT INTO raw_inputs (user_id, source_id, external_id, received_utc, content_hash, content, status) "
        "VALUES (1, ?, 'chem_1', '2026-10-19T12:00Z', 'h', '{}', 'extracted')",
        [source],
    ).lastrowid
    lecture = '{"title": "CHEM", "preset": "Class", "start": "2026-10-20T12:20", "end": "2026-10-20T13:10"}'
    app.conn.execute(
        "INSERT INTO suggestions (user_id, raw_input_id, batch, command, input, quotes, created_utc) "
        "VALUES (1, ?, 'repeat:chem', 'add', ?, '{}', '2026-10-19T12:00Z')",
        [raw, lecture],
    )
    return "repeat:chem"


def a_calendar(app: App) -> str:
    app.conn.execute(
        "INSERT INTO kv (user_id, key, value) VALUES (1, 'google_calendars', ?)",
        ['[{"id": "school@group", "name": "School", "primary": false}]'],
    )
    return "school@group"


def template_project(app: App) -> int:
    return app.do("template_apply", template="Essay", title="essay", hours=6, due="2026-10-30T17:00")["item"]["id"]


ALL_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def import_sample(app: App) -> dict[str, Any]:
    folder = Path(tempfile.mkdtemp())
    (folder / "todos.json").write_text(json.dumps([{"id": "A", "title": "PS 3", "horizon": "shortTerm"}]))
    rules = {"categories": [{"name": "Classes", "color": "blue", "pattern": "lec"}]}
    (folder / "categories.json").write_text(json.dumps(rules))
    return {"todos_path": str(folder / "todos.json"), "categories_path": str(folder / "categories.json")}


def chroma_sample(app: App) -> dict[str, Any]:
    folder = Path(tempfile.mkdtemp())
    (folder / "colors.json").write_text(json.dumps({"CAL:EVENT": "blue"}))
    return {"colors_path": str(folder / "colors.json")}


def conflict_sample(app: App) -> dict:
    """A sleep rule asking more than the nights give (commands/conflicts.py): answered with an earlier bedtime."""
    app.do("rule_add", text="at least 9 hours of sleep", strength="Strongly")
    return {"key": "sleep:mon,tue,wed,thu", "option": "bedtime"}


def connected_todoist(app: App) -> int:
    """A Todoist connected as integration_connect leaves it (C96), without asking Todoist."""
    found = app.conn.execute("SELECT id FROM sources WHERE kind = 'todoist'").fetchone()
    if found:
        return int(found[0])
    cursor = app.conn.execute(
        "INSERT INTO sources (kind, name, config) VALUES ('todoist', 'Todoist', '{\"arrival\": \"inbox_first\"}')"
    )
    return int(cursor.lastrowid or 0)


def connected_notion(app: App) -> int:
    """A Notion connected as integration_connect leaves it (C101), without asking Notion."""
    found = app.conn.execute("SELECT id FROM sources WHERE kind = 'notion'").fetchone()
    if found:
        return int(found[0])
    cursor = app.conn.execute(
        "INSERT INTO sources (kind, name, config) VALUES ('notion', 'Notion', '{\"arrival\": \"inbox_first\"}')"
    )
    return int(cursor.lastrowid or 0)


def a_break(app: App) -> int:
    return app.do("vacation_add", name="Fall break", start="2026-10-19", end="2026-10-21")["vacation"]["id"]


HOME_CALENDAR = {
    "id": "home",
    "name": "Home",
    "account": "iCloud",
    "type": "caldav",
    "color": "#3a5a8c",
    "writable": True,
}
SAMPLES: dict[str, Callable[[App], dict[str, Any]]] = {
    "vacation_add": lambda app: {"name": "Fall break", "start": "2026-10-21", "end": "2026-10-23", "mode": "off"},
    "vacation_edit": lambda app: {"id": a_break(app), "mode": "off", "pause": {"repeating": "only", "tags": ["CS"]}},
    "vacation_delete": lambda app: {"id": a_break(app)},
    "break_suggestion": lambda app: (
        app.do("add", title="Vacation", when="fixed", start="2026-10-21T00:00", end="2026-10-23T00:00"),
        {"key": "break:2026-10-21:2026-10-22", "take": True},
    )[1],
    "vacation_tick": lambda app: (a_break(app), {"date": "2026-10-19", "item_id": essay(app), "ticked": True})[1],
    "import_personal": import_sample,
    "import_chroma_colors": chroma_sample,
    "duplicates_merge": lambda app: {
        "groups": [{"keep": essay(app), "drop": [app.do("add", title="Copy", duration_min=30)["item"]["id"]]}]
    },
    "not_duplicates": lambda app: {"ids": [essay(app), essay(app)]},
    "review_again": lambda app: {},
    "ask_later": lambda app: {"key": "durations", "evidence": "8"},
    "reviewed": lambda app: (app.do("review_again"), {"ids": [essay(app)], "keep": False})[1],
    "event_going": lambda app: {"title": "Poker night"},
    "event_category": lambda app: {
        "id": app.do("add", title="Poker night", when="fixed", start="2026-10-20T19:00", end="2026-10-20T22:00")[
            "item"
        ]["id"],
        "category": "",
    },
    "category_merge": lambda app: (
        app.do(
            "settings_set",
            key="categories",
            value={
                "categories": [
                    {"name": "Campus", "color": "yellow", "pattern": "fest"},
                    {"name": "Social", "color": "pink", "pattern": "party"},
                ]
            },
        ),
        {"name": "Campus", "into": "Social"},
    )[1],
    "sleep_mark": lambda app: (app.do("settings_set", key="sleep_tracking", value={"on": True}), {"kind": "up"})[1],
    "sleep_mark_edit": lambda app: {"id": slept(app), "at": "2026-10-19T07:30"},
    "sleep_mark_remove": lambda app: {"id": slept(app)},
    "sleep_skip": lambda app: {"date": "2026-10-18", "kind": "bed"},
    "nap_start": lambda app: (app.do("settings_set", key="sleep_tracking", value={"on": True}), {})[1],
    "nap_end": lambda app: (
        app.do("settings_set", key="sleep_tracking", value={"on": True}),
        app.do("nap_start", at="2026-10-19T08:30"),
        {},
    )[2],
    "nap_log": lambda app: (napped(app), {"start": "2026-10-17T15:00", "end": "2026-10-17T15:30"})[1],
    "nap_edit": lambda app: {"id": napped(app), "start": "2026-10-18T14:50"},
    "nap_remove": lambda app: {"id": napped(app)},
    "meal_start": lambda app: (app.do("settings_set", key="meal_tracking", value={"on": True}), {})[1],
    "meal_end": lambda app: (
        app.do("settings_set", key="meal_tracking", value={"on": True}),
        app.do("meal_start", at="2026-10-19T08:30"),
        {},
    )[2],
    "meal_log": lambda app: (eating(app), {"kind": "lunch", "start": "2026-10-18T12:00", "end": "2026-10-18T12:30"})[1],
    "meal_skip": lambda app: (eating(app), {"kind": "lunch"})[1],
    "meal_edit": lambda app: {"id": eating(app), "start": "2026-10-19T07:30"},
    "meal_remove": lambda app: {"id": eating(app)},
    "meal_use_length": longer_lunches,
    "meal_use_time": late_lunches,
    "meal_plan": breakfasts,
    "integration_set": lambda app: {"id": connected_todoist(app), "arrival": "straight"},
    "integration_disconnect": lambda app: {"id": connected_todoist(app), "keep": True},
    "integration_list_set": lambda app: {"id": connected_notion(app), "list": "ds-projects", "on": False},
    "other_way_pick": lambda app: {"weights": {"energy": 2.0}, "seed": 1, "rule_totals": {"energy": 100}},
    "add": add_sample,
    "plate_save": lambda app: {"lines": [{"text": "Work 9-5 weekdays"}, {"text": "essay due friday ~2h"}]},
    "edit": lambda app: {"id": essay(app), "title": "long essay", "duration_min": 180},
    "drop": lambda app: {"id": essay(app)},
    "reopen": reopen_sample,
    "archived_ok": archived_sample,
    "archived_restore": archived_sample,
    "done": lambda app: {"id": essay(app), "actual_min": 100},
    "stuck": lambda app: {"id": essay(app), "note": "can't find the reading"},
    "rule_win": lambda app: {"winner": "deep_run", "loser": "chunk_cost"},
    "depend": lambda app: {"item_id": essay(app), "depends_on_id": chore(app)},
    "undepend": undepend_sample,
    "area_add": lambda app: {"name": "Psych"},
    "area_edit": lambda app: {"id": app.do("area_add", name="Psych")["id"], "name": "Psychology"},
    "progress": lambda app: {"id": essay(app), "share": 0.5},
    "start": lambda app: {"id": chore(app)},
    "stop": stop_sample,
    "started_at": started_at_sample,
    "sitting_edit": lambda app: timed(app) | {"new_start": "2026-10-19T09:00", "new_end": "2026-10-19T09:20"},
    "sitting_delete": timed,
    "log": lambda app: {"id": essay(app), "start": "2026-10-19T07:45", "end": "2026-10-19T08:30"},
    "review_submit": review_sample,
    "pin": lambda app: {"id": chore(app), "start": "2026-10-19T15:00", "kind": "locked"},
    "unpin": lambda app: {"id": a_pin(app)},
    "shove": lambda app: {"range": "1h"},
    "unshove": a_shove,
    "series_add": lambda app: {"title": "gym", "every": "mon,wed", "duration_min": 60},
    "repeat": lambda app: {"id": essay(app), "every": "week"},
    "event_keep": lambda app: {
        "id": app.do("add", title="Gym", when="fixed", start="2026-10-20T12:00", end="2026-10-20T13:00")["item"]["id"]
    },
    "event_calendar": lambda app: {  # one kept only in Friday, onto a calendar of the Mac's
        "id": (
            app.do(
                "mac_sync",
                calendars=[HOME_CALENDAR],
                events=[],
                since="2026-10-18T00:00:00-04:00",
                until="2026-12-14T00:00:00-05:00",
            ),  # fmt: skip
            app.do("add", title="Lab", when="fixed", start="2026-10-21T10:00", end="2026-10-21T11:00", calendar=""),
        )[1]["item"]["id"],
        "calendar": "home",
    },
    "event_choice": lambda app: {
        "id": app.do("add", title="Lecture", when="fixed", start="2026-10-20T10:00", end="2026-10-20T11:00")["item"][
            "id"
        ],
        "choice": "through",
    },
    "event_hold": lambda app: {
        "id": app.do("add", title="A4dd", when="fixed", start="2026-10-20T21:00", end="2026-10-20T23:00")["item"]["id"],
        "task_id": essay(app),
    },
    "series_edit": lambda app: {"id": gym(app)["series_id"], "from_date": "2026-10-26", "duration_min": 90},
    "series_stop": lambda app: {"id": gym(app)["series_id"]},
    "ongoing_add": lambda app: {"title": "Spanish", "hours_per_week": 2.5},
    "ongoing_set": lambda app: {"id": guitar(app), "hours_per_week": 4, "rhythm_days": 2, "priority": 5, "carry": 1},
    "ongoing_delete": lambda app: {"id": guitar(app)},
    "project_archive": lambda app: {"id": poster(app)},
    "project_unarchive": lambda app: {"id": poster(app, archived=True)},
    "project_delete": lambda app: {"id": poster(app, archived=True)},
    "project_set": lambda app: {"id": poster(app), "pacing": "front", "early_days": 2},
    "series_spacing": lambda app: {"id": gym(app)["series_id"], "days": 3},
    "series_end": lambda app: {"id": gym(app)["series_id"], "times": 2},
    "series_delete": lambda app: {"id": gym(app)["series_id"]},
    "report": lambda app: {"where": "plan", "message": "the calendar went blank"},
    "series_resume": lambda app: {"id": app.do("series_stop", id=gym(app)["series_id"])["id"]},
    "skip": lambda app: {"id": occurrence(app)},
    "settings_set": lambda app: {"key": "daily_cap", "value": dict.fromkeys(ALL_DAYS, 8)},
    "setup_save": lambda app: app.do("setup")["answers"] | {"focus_hours": 2},
    "pace": lambda app: {"name": "easy", "for_days": 3},
    "pace_save": lambda app: {"name": "Gentle", "capacity": 0.8},
    "pace_delete": lambda app: {"name": "Push"},
    "day_override": lambda app: {"date": "2026-10-20", "bedtime": "01:00", "cap_hours": 6},
    "materialize": materialize_sample,
    "close_day": close_day_sample,
    "settle": settle_sample,
    "compare_answer": compare_sample,
    "proposal_answer": proposal_sample,
    "checkin": lambda app: {"state": "tired"},
    "learn_apply": lambda app: {"version": profile_row(app, "suggested")},
    "learn_reject": lambda app: {"version": profile_row(app, "suggested")},
    "learn_reset": lambda app: {"module": "all"},
    "learn_module": learn_module_sample,
    "source_add": lambda app: {"name": "Canvas", "url": "https://example.edu/feed.ics"},
    "source_edit": lambda app: {"id": a_source(app), "trusted": True},
    "source_remove": lambda app: {"id": a_source(app), "forget": True},
    "sync_now": lambda app: {},
    "week_note": lambda app: {"week": "2026-10-19", "feel": "Busy"},
    "reorder": lambda app: {"parent_id": essay(app), "ids": []},
    "step_any_time": lambda app: {
        "id": app.do("add", text="outline ~1h", parent_id=essay(app))["item"]["id"],
        "any_time": True,
    },
    "go_on_without": lambda app: {"id": a_step_waited_for(app)},
    "step_waits": lambda app: {
        "id": app.do("add", text="draft ~2h", parent_id=essay(app))["item"]["id"],
        "after": [],
    },
    "rule_add": lambda app: {"text": "lunch before 1pm"},
    "event_optional": lambda app: {"title": "Gym", "mode": "optional"},
    "phone_set": lambda app: {"on": True},
    "phone_forget": lambda app: {"id": a_paired_phone(app)},
    "rule_set": lambda app: {"name": "daily_load", "enabled": False},
    "rule_edit": lambda app: {"name": "daily_load", "number": 6},
    "rule_remove": lambda app: {"name": "same_course"},
    "mail_retry": lambda app: {"id": a_skipped_mail(app)},
    "repeats_import": lambda app: {"repeats": [{"batch": a_waiting_repeat(app)}]},
    "repeats_leave_out": lambda app: {"batch": a_waiting_repeat(app)},
    "calendar_set": lambda app: {"id": a_calendar(app), "on": True, "kind": "Class"},
    "events_to_calendar": unsent_event,
    "kind_add": lambda app: {"name": "Lab report", "like": "Assignment"},
    "kind_remove": lambda app: {"name": "Errand", "move_to": "Chore"},
    "token_remove": lambda app: {"name": app.do("token_add", name="claude")["name"]},
    "document_add": lambda app: {"name": "syllabus", "content": "PS1 due Friday"},
    "document_retry": lambda app: {"id": a_failed_document(app)},
    "suggestion_accept": lambda app: {"id": a_suggestion(app)},
    "suggestion_reject": lambda app: {"id": a_suggestion(app)},
    "suggestion_restore": lambda app: {"id": set_aside(app)},
    "batch_accept": lambda app: {"batch": a_batch(app)},
    "review_task": review_task_sample,
    "resolve": lambda app: {"unlock_pin_ids": [a_lock(app)]},
    "lock_keep": lock_keep_sample,
    "late_accept": late_accept_sample,
    "conflict_resolve": conflict_sample,
    "template_apply": lambda app: {"template": "Essay", "title": "essay", "hours": 6, "due": "2026-10-30T17:00"},
    "template_save": lambda app: {"name": "Mine", "project_id": template_project(app)},
    "undo": lambda app: {"command_id": app.full("add", payload={"text": "x ~30m"}).command_id},
    "apart_say": said_apart,
    "learn_order": lambda app: {"first": "Reading", "then": "Assignment", "use": True},
    "whatif_keep": lambda app: {
        "changes": [
            {"command": "add", "input": {"text": "coffee with Sam tue 3pm-4pm"}},
            {"command": "edit", "input": {"id": -1, "title": "Coffee with Sam and Lee"}},
        ]
    },
}
NOT_UNDOABLE: set[str] = set()
UNLOGGED = {name for name, spec in REGISTRY.items() if not spec.logged}


def a_failed_document(app: App) -> int:
    app.do("document_add", name="syllabus.pdf", media_type="application/pdf", content="JVBERi0=")
    raw = app.table("raw_inputs")[-1]["id"]
    app.conn.execute("UPDATE raw_inputs SET status = 'failed', error = 'no key' WHERE id = ?", [raw])
    return raw


def a_paired_phone(app: App) -> str:
    """A phone paired as its code does it, without asking this Mac's Tailscale for the code's address."""
    from friday.commands import phones

    phones.store(app.conn, 1, "phone_codes", {phones.digest("code"): {"until": app.now_utc + 5}})
    phones.pair(app.conn, 1, "code", "iPhone", app.now_utc)
    return next(iter(phones.stored(app.conn, 1, "phones")))


def test_every_mutating_command_has_a_sample() -> None:
    mutating = {name for name, spec in REGISTRY.items() if spec.mutates and spec.logged}
    assert mutating - NOT_UNDOABLE == set(SAMPLES)


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_preview_leaves_no_trace(app: App, name: str) -> None:
    payload = SAMPLES[name](app)
    before, logged = state(app), len(app.table("command_log"))
    result = app.full(name, payload=payload, preview=True, provisional=False)
    assert result.preview and result.command_id is None
    assert state(app) == before and len(app.table("command_log")) == logged


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_undo_restores_every_row(app: App, name: str) -> None:
    payload = SAMPLES[name](app)
    kv = lambda: [r for r in app.table("kv") if r["key"] != "generation"]  # noqa: E731  (undo bumps the counter)
    seen = (lambda: state(app) | {"kv": kv()}) if name in KV_STATE else (lambda: state(app))
    before = seen()
    applied = app.full(name, payload=payload, provisional=False)
    assert seen() != before
    app.do("undo", command_id=applied.command_id)
    assert seen() == before


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_a_repeated_idempotency_key_returns_the_stored_result(app: App, name: str) -> None:
    payload = SAMPLES[name](app)
    first = app.full(name, payload=payload, idempotency_key="k1", provisional=False)
    after_first = state(app)
    again = app.full(name, payload=payload, idempotency_key="k1", provisional=False)
    assert again.repeated and again.command_id == first.command_id and again.result == first.result
    assert state(app) == after_first


def test_undo_is_refused_when_a_later_command_changed_the_rows(app: App) -> None:
    item_id = essay(app)
    first = app.full("edit", payload={"id": item_id, "title": "draft"}, provisional=False)
    later = app.full("edit", payload={"id": item_id, "title": "final"}, provisional=False)
    with pytest.raises(FieldError, match=r"final was edited since\. Undo that first$"):  # its number: test_writer.py
        app.do("undo", command_id=first.command_id)
    app.do("undo", command_id=later.command_id)
    app.do("undo", command_id=first.command_id)
    assert app.do("item", id=item_id)["item"]["title"] == "essay"


def test_an_undo_can_be_undone_and_a_command_is_undone_only_once(app: App) -> None:
    added = app.full("add", payload={"text": "x ~30m"}, provisional=False)
    undone = app.full("undo", payload={"command_id": added.command_id}, provisional=False)
    with pytest.raises(FieldError, match="undone already"):
        app.do("undo", command_id=added.command_id)
    app.do("undo", command_id=undone.command_id)
    assert [i["title"] for i in app.do("items")] == ["x"]
    app.do("undo", command_id=added.command_id)
    assert app.do("items") == []


def test_unlogged_commands_are_only_those_with_no_undo_or_a_secret_result() -> None:
    assert {
        "replan",
        "ask_ai",
        "ask_claude",
        "mac_sync",
        "mac_write_start",
        "mac_written",
        "token_add",
        "phone_pair",  # its result holds a pairing code
        "google_connect",
        "google_connect_cancel",
        "google_client_save",
        "google_remove",
        "ai_key_set",  # a secret: never logged
        "gmail_app_set",  # an app password: never logged
        "integration_connect",  # a service's token: never logged (C96)
        "integration_sign_in",  # opens a service's sign-in page; nothing changes until you're back (C109)
        "google_tasks_connect",  # rides the Google sign-in; Disconnect takes it back (C110)
        "mail_app_set",  # a mailbox's app password: never logged (C99)
        "reminders_sync",  # the Mac app's reading of your reminders, like mac_sync (C100)
        "reminder_written",  # the Mac app saying a change reached Reminders (C100)
        "mac_plan_report",  # the Mac app saying why the plan's calendar isn't there: a reading (23 Dec)
        "phone_link_report",  # the Mac app saying how its iPhone link is going, every minute: a reading (C145)
        "shortcuts_report",  # the Mac app saying which keys it couldn't take: a reading (22 Dec)
        "mail_app_forget",
        "local_model_use",  # a download or a removal on this Mac: nothing Friday can take back
        "local_model_cancel",
        "terms_accept",  # the record that you agreed, which no Undo takes back (24 Dec)
        "backup_restore",  # the log itself goes back with it (24 Dec): "Come back to today" is its undo
        "tour_offered",  # the app's own flag, nothing of yours
        "tip_shown",  # a pro tip shown or closed (#23): what the app showed, nothing of yours to undo
        # Friday's own updater: a look, a download beside the app or the popup put off; nothing of yours to undo
        "update_check",
        "update_later",
        "update_start",
        "update_stop",
        "update_install",  # Friday for Linux puts a downloaded version in (core/linux_app.py): no undo
        "whats_new_seen",
        # test users (H224): a code joined or left; Stop being a test user's toast has its own Undo (it joins again)
        "update_test_join",
        "update_test_leave",
        "update_test_invite",  # an invite used (H233): the site answers with this device's key, a secret
    } == UNLOGGED


def test_a_command_that_changed_nothing_has_nothing_to_undo(app: App) -> None:
    nothing = app.full("edit", payload={"id": essay(app)}, provisional=False)
    with pytest.raises(FieldError, match="That change left nothing to undo"):
        app.do("undo", command_id=nothing.command_id)
    with pytest.raises(FieldError, match=r"There's nothing to undo \(no change C999\)"):
        app.do("undo", command_id=999)


def test_an_unknown_command_is_refused_by_name(app: App) -> None:
    with pytest.raises(FieldError, match="no command named 'frobnicate'"):
        app.do("frobnicate")


def test_a_time_said_in_words_must_be_a_time(app: App) -> None:
    with pytest.raises(FieldError, match="'whenever' is not a time like 2026-10-20T14:00 or tue 14:00"):
        app.do("pin", id=essay(app), start="whenever")


def test_before_setup_a_time_is_refused_until_the_timezone_is_set(tmp_path: Path) -> None:
    fresh = App(connect(tmp_path / "friday.db"), to_utc(parse_local(MONDAY_9), TZ))
    with pytest.raises(FieldError, match="timezone: not set yet; run `fridayd init`"):
        fresh.do("add", title="Gym", when="fixed", start="2026-10-20T14:00", end="2026-10-20T15:00")


def test_before_setup_a_replan_is_refused_until_the_timezone_is_set(tmp_path: Path) -> None:
    fresh = App(connect(tmp_path / "friday.db"), to_utc(parse_local(MONDAY_9), TZ))
    with pytest.raises(FieldError, match="timezone"):
        fresh.do("replan")


def test_only_logged_changes_can_be_tried(app: App) -> None:
    with pytest.raises(FieldError, match="'settings' isn't a change Friday can try"):
        tried(app.conn, "settings", {}, lambda conn: None, now_utc=app.now_utc)
    done, _ = tried_many(
        app.conn, [("settings", {}), ("nope", {}), ("add", {"text": "x ~30m"})], lambda conn, d: d, now_utc=app.now_utc
    )
    assert [d.error for d in done] == [
        "'settings' isn't a change Friday can try",
        "'nope' isn't a change Friday can try",
        None,
    ]
    assert done[2].created and app.do("items") == []


# 24 Dec, the second audit: `friday --help` and the API's page showed each command's first line, which stopped in the
# middle of a sentence ("Undo a command; the ones it"), and seven said only their name.


def test_every_command_says_what_it_does_in_a_whole_sentence() -> None:
    odd = {
        s.name: s.summary
        for s in REGISTRY.values()
        if not s.summary.endswith((".", "?", "!")) or " " not in s.summary or "\n" in s.summary
        or s.summary.count("(") != s.summary.count(")") or s.summary.count("\"") % 2
    }  # fmt: skip
    assert odd == {}


@pytest.mark.parametrize(
    ("doc", "said"),
    [("Undo a command.\n\nMore.", "Undo a command."),
     ("Change a setting (one key,\n    checked) for good. Then more.", "Change a setting (one key, checked) for good."),
     ("Move it (15 Nov, the user: \"it (all) moved. Why?\") to a day. More.", "Move it to a day."),  # no dated notes
     ("Say \"Do it. Now.\" to it. And more.", "Say \"Do it. Now.\" to it."),
     ("Read e.g. Todoist, at 3.5 h. More", "Read e.g. Todoist, at 3.5 h."),
     ("It opens once; the ? opens it whenever. More", "It opens once; the ? opens it whenever."),
     ("No full stop", "No full stop.")],
)  # fmt: skip
def test_the_first_sentence_is_read_whole(doc: str, said: str) -> None:
    assert registry.first_sentence(doc) == said
