"""A world to stress: a fresh database driven through the registry as the app drives it, a clock moved by hand, every
replan timed stage by stage (snapshot, solve, assemble, save) and its plan checked, and every command's own time
(with the executor's quick placement the app shows at once) recorded too.

Isolation is the tests' (tests/conftest.py), set up by `isolated()`: friday.toml in a temporary folder, no Anthropic
key, no `claude` command, no Google sign-in page."""

import contextlib
import json
import os
import socket
import sqlite3
import tempfile
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from friday.commands.all import REGISTRY  # noqa: F401  (registers the commands)
from friday.commands.registry import run
from friday.core import steps, vacations
from friday.core.db import connect, rows
from friday.core.items import FieldError
from friday.core.quickadd import MEAL
from friday.core.rows import item_from_row
from friday.core.settings import minutes_of
from friday.core.time import format_utc, parse_local, parse_utc, planning_date, planning_day_start_utc, to_utc
from friday.engine.checker import check
from friday.planner.assemble import assemble
from friday.planner.build import MEAL_REACH_MIN, BuildInput
from friday.planner.prepare import build_input
from friday.planner.service import lock_conflicts, save_plan
from friday.planner.snapshot import event_holds, take_snapshot
from friday.planner.solve import solve
from friday.planner.store import event_links, kv_get, load_settings

# Other computers a run tried to reach (`isolated` stops each, and says so here: code that takes a failed call for being
# offline would hide it).
CALLED: list[str] = []
HERE = {"localhost", "127.0.0.1", "::1", "", None}


@contextlib.contextmanager
def isolated() -> Iterator[Path]:
    """The tests' isolation for a whole run: nothing reads your config, calls the AI or reaches another computer."""
    import google_auth_oauthlib.flow

    from friday.ingest import llm

    def no_google_page(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("stress runs don't open Google's sign-in page")

    def here_only(address: Any) -> None:
        host = address[0] if isinstance(address, tuple) else address
        if host not in HERE:
            CALLED.append(str(host))
            raise OSError(f"a stress run stays on this computer: {host} wasn't called")

    def find(host: Any, *args: Any, **kwargs: Any) -> Any:
        here_only((host,))
        return finds(host, *args, **kwargs)

    def connect_here(sock: socket.socket, address: Any) -> Any:
        if sock.family != getattr(socket, "AF_UNIX", None):
            here_only(address)
        return connects(sock, address)

    finds, connects = socket.getaddrinfo, socket.socket.connect
    saved = (os.environ.get("FRIDAY_CONFIG"), os.environ.get("ANTHROPIC_API_KEY"), llm.cli_path,
             google_auth_oauthlib.flow.InstalledAppFlow.run_local_server)  # fmt: skip
    with tempfile.TemporaryDirectory(prefix="friday-stress-") as folder:
        os.environ["FRIDAY_CONFIG"] = str(Path(folder) / "friday.toml")
        os.environ.pop("ANTHROPIC_API_KEY", None)
        llm.cli_path = lambda: None
        socket.getaddrinfo, socket.socket.connect = find, connect_here  # type: ignore[method-assign,assignment]
        google_auth_oauthlib.flow.InstalledAppFlow.run_local_server = no_google_page  # type: ignore[method-assign]
        try:
            yield Path(folder)
        finally:
            socket.getaddrinfo, socket.socket.connect = finds, connects  # type: ignore[method-assign]
            llm.cli_path = saved[2]
            google_auth_oauthlib.flow.InstalledAppFlow.run_local_server = saved[3]  # type: ignore[method-assign]
            for key, value in (("FRIDAY_CONFIG", saved[0]), ("ANTHROPIC_API_KEY", saved[1])):
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


@dataclass
class Replan:
    """One replan: what it was after, how long each stage took, what the solver said and what the checks found."""

    scenario: str
    step: str
    open_items: int
    events: int
    snapshot_s: float
    solve_s: float
    assemble_s: float
    save_s: float
    total_s: float
    solver: dict[str, Any]
    late: int
    blocks: int
    overloaded: bool
    status: str
    issues: list[str] = field(default_factory=list)
    moved_share: float | None = None  # of the future plan, against the plan before (stability), when asked


@dataclass
class Command:
    scenario: str
    command: str
    seconds: float
    provisional: int  # quick placements the app showed at once


@dataclass
class World:
    """A student's Friday in a throwaway database."""

    name: str
    conn: sqlite3.Connection
    now: int
    tz: str = "America/New_York"
    replans: list[Replan] = field(default_factory=list)
    commands: list[Command] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @classmethod
    def fresh(cls, folder: Path, name: str, now_local: str, tz: str = "America/New_York", **settings: Any) -> "World":
        """An empty database set up the way setup leaves one: timezone, sleep, and whatever `settings` give."""
        conn = connect(folder / f"{name}.db")
        world = cls(name, conn, to_utc(parse_local(now_local), tz), tz)
        world.do("settings_set", key="time", value={"timezone": tz, "horizon_days": settings.pop("horizon_days", 14)})
        night = {"bedtime": settings.pop("bedtime", "23:30"), "wake": settings.pop("wake", "07:30"), "margin_min": 60}
        world.do(
            "settings_set", key="sleep", value=dict.fromkeys(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), night)
        )
        for key, value in settings.items():
            world.do("settings_set", key=key, value=value)
        return world

    def do(self, command: str, /, quick: bool = False, **payload: Any) -> Any:
        """Run a command as the app does (`quick`: with the executor's placement the app shows at once), timed."""
        began = time.perf_counter()
        out = run(self.conn, command, payload, now_utc=self.now, actor="you", provisional=quick)
        self.commands.append(Command(self.name, command, time.perf_counter() - began, len(out.provisional or [])))
        return out.result

    def try_do(self, command: str, /, **payload: Any) -> Any:
        """A command that may rightly be refused: the refusal is returned, not raised. A crash is no refusal (23 Dec:
        every error was taken for one here, so no crash in a random world was ever reported)."""
        try:
            return self.do(command, **payload)
        except (FieldError, ValidationError) as error:
            return error

    def at(self, local: str) -> "World":
        self.now = to_utc(parse_local(local), self.tz)
        return self

    def later(self, minutes: int) -> "World":
        self.now += minutes
        return self

    def replan(self, step: str, warm: bool = True, stability: bool = False) -> Replan:
        """Replan as the solver worker does, each stage timed; the plan checked; the record kept."""
        before = self.future_blocks() if stability else None
        t0 = time.perf_counter()
        snapshot = take_snapshot(self.conn, self.now)
        t1 = time.perf_counter()
        solved = solve(snapshot, warm)
        t2 = time.perf_counter()
        assembled = assemble(snapshot, solved)
        conflicts = lock_conflicts(snapshot, assembled)
        if conflicts:  # as planner.service.plan_snapshot: the plan keeps them, the Inbox asks
            assembled.report["conflicts"] = conflicts
        t3 = time.perf_counter()
        save_plan(self.conn, snapshot, assembled, step)
        t4 = time.perf_counter()
        self.problem = solved.problem  # its nights: the checks compare the plan with the nights the planner had
        issues = [f"wall {v}" for v in check(solved.problem, solved.result.plan)]
        grid = solved.problem.grid
        coarse = [int(grid.start[s]) for s in range(grid.S) if int(grid.units[s]) > 1]
        issues += plan_issues(self, assembled.status, min(coarse) if coarse else None)
        issues += spacing_issues(self, solved.inp)
        if len(self.replans) % PHONE_EVERY == 0:
            issues += phone_issues(self)
        status = self.do("status")
        record = Replan(
            scenario=self.name,
            step=step,
            open_items=sum(1 for i in snapshot.items if i.status == "todo" and i.when != "fixed"),
            events=sum(1 for i in snapshot.items if i.status == "todo" and i.when == "fixed"),
            snapshot_s=t1 - t0,
            solve_s=t2 - t1,
            assemble_s=t3 - t2,
            save_s=t4 - t3,
            total_s=t4 - t0,
            solver=dict(assembled.report.get("solve", {})),
            late=len(status["late_items"]),
            blocks=len(assembled.blocks),
            overloaded=solved.overloaded,
            status=assembled.status,
            issues=issues,
        )
        if before is not None:
            record.moved_share = moved_share(before, self.future_blocks())
        self.replans.append(record)
        return record

    def future_blocks(self) -> set[tuple[int, str, str]]:
        plan = self.do("plan", start=self.local(self.now), end=self.local(self.now + 14 * 1440))
        return {(b["item_id"], b["start"], b["end"]) for b in plan["blocks"] if b["start"] >= self.local(self.now)}

    def local(self, minutes: int) -> str:
        from friday.core.time import format_local, to_local

        return format_local(to_local(minutes, self.tz))


def spacing_issues(world: World, made: BuildInput) -> list[str]:
    """What the pages read the plan with (the Dock's now, Try elsewhere, what gives) isn't what the plan was made
    from: they build with the spacing the replan saved (9 Dec), so their repeats must wait on each other as the plan's
    do, with no trial plan of their own."""
    read = build_input(take_snapshot(world.conn, world.now))
    if read.spacing != made.spacing:
        return [f"spacing: the pages read {read.spacing}, the plan was made with {made.spacing}"]
    if list(read.items) != list(made.items) or list(read.dependencies) != list(made.dependencies):
        return ["spacing: the pages' repeats wait on each other otherwise than the plan's"]
    return []


PHONE_EVERY = 10  # replans between looks at what the phone shows: its snapshot asks the Dock's question, which is slow


def phone_issues(world: World) -> list[str]:
    """What Friday on your iPhone would show that the Mac's pages don't (C145, 9 Dec): its week against the Plan page's
    for the week from today's start, worked out here from the world's own zone and day start (daylight-saving nights,
    half-hour zones, a day that turns late), and its to-dos, Inbox and badge against the Mac's own answers."""
    from datetime import date, timedelta  # noqa: PLC0415

    from friday.core.time import planning_day_start_utc  # noqa: PLC0415

    said, status = world.do("phone_snapshot"), world.do("status")
    settings = world.do("settings")["time"]
    start = settings["day_start"]
    day_start = int(start[:2]) * 60 + int(start[3:])
    today = date.fromisoformat(said["today"])
    first = planning_day_start_utc(today, world.tz, day_start)
    last = planning_day_start_utc(today + timedelta(days=7), world.tz, day_start)
    out = []
    if said["plan"] != world.do("plan", start=world.local(first), end=world.local(last), with_hidden=True):
        out.append(f"phone: the week from {said['today']} isn't the Plan page's")
    if said["todos"] != world.do("items"):
        out.append("phone: its to-dos aren't To-do's")
    if said["decisions"] != status["decisions"] or said["badge"] != len(status["decisions"]):
        out.append(f"phone: its badge {said['badge']} isn't the Dock's {len(status['decisions'])}")
    if (said["generation"], said["timer"]) != (status["generation"], status["timer"]):
        out.append("phone: its generation or timer isn't the status's")
    return out


def moved_share(before: set[tuple[int, str, str]], after: set[tuple[int, str, str]]) -> float:
    """How much of the plan a replan changed: the blocks not kept as they were, over all of them."""
    if not before and not after:
        return 0.0
    return 1 - len(before & after) / max(len(before | after), 1)


def plan_issues(world: World, status: str, coarse_from: int | None = None) -> list[str]:
    """What the saved plan gets wrong, checked from the database rather than the engine: work over events that hold
    their time, blocks over each other or before now, more planned than is left, a due passed without saying so,
    work before its release or before what it waits on, a locked pin not kept."""
    conn, now = world.conn, world.now
    plan = rows(conn, "SELECT id, report FROM plans WHERE user_id = 1 ORDER BY id DESC LIMIT 1")
    if not plan:
        return []
    cut = -(-now // 15) * 15
    blocks = [
        (r["item_id"], parse_utc(r["start_utc"]), parse_utc(r["end_utc"]), bool(r["tentative"]))
        for r in rows(conn, "SELECT * FROM blocks WHERE plan_id = ? AND end_utc > ?", [plan[0]["id"], format_utc(cut)])
    ]
    items = {r["id"]: r for r in rows(conn, "SELECT * FROM items WHERE user_id = 1")}
    out: list[str] = []
    future = [b for b in blocks if b[1] >= cut]
    # Blocks over each other.
    ordered = sorted(future, key=lambda b: b[1])
    for a, b in zip(ordered, ordered[1:], strict=False):
        if b[1] < a[2] and not (a[3] or b[3]):
            out.append(f"overlap T{a[0]} and T{b[0]} at {world.local(b[1])}")
    # Work over an event that holds its time (one a break pauses doesn't: 23 Dec, a gym class on a break's day; nor
    # does one whose time you gave the work, `event_hold`: 24 Dec).
    settings = load_settings(conn)
    breaks = vacations.load(conn, 1, settings["breaks"])
    day_start = minutes_of(settings["time"].day_start)
    held = event_holds(conn, 1)  # event → the to-do its time is for
    paused: frozenset[int] = frozenset()
    if breaks:
        calendars = {k: link.calendar for k, link in event_links(conn, 1).items()}
        _, paused = vacations.on_break(tuple(item_from_row(i) for i in items.values()), breaks, settings, calendars)
    events = [
        (parse_utc(i["start_utc"]), parse_utc(i["end_utc"]), i["title"], held.get(i["id"]))
        for i in items.values()
        if i["when_kind"] == "fixed"
        and i["status"] == "todo"
        and i["blocks_time"]
        and not i["free"]
        and i["start_utc"]
        and i["end_utc"]
        and i["id"] not in paused
    ]
    optional = optional_titles(world)
    for item_id, start, end, _ in future:
        for es, ee, title, task in events:
            if start < ee and end > es and task != item_id and not any(o in title.lower() for o in optional):
                out.append(f"T{item_id} over event {title!r} at {world.local(max(start, es))}")
                break
    # More planned than is left; a due passed without being reported late; before release.
    late = {i["item_id"] for i in world.do("status")["late_items"]}
    left = remaining(world)
    # Beyond the fine days the grid's slots are 30 minutes, so a 45-minute task fills an hour there: allowed.
    fine_end = coarse_from if coarse_from is not None else now + fine_days(conn) * 1440
    timed = {r["item_id"] for r in rows(conn, "SELECT item_id FROM timer")}
    per_item: dict[int, int] = {}
    coarse: dict[int, int] = {}
    for item_id, start, end, tentative in future:
        if not tentative:
            per_item[item_id] = per_item.get(item_id, 0) + end - start
            if start >= fine_end:
                coarse[item_id] = coarse.get(item_id, 0) + 1
    for item_id, minutes in per_item.items():
        item = items.get(item_id)
        if item is None or item["status"] != "todo":
            out.append(f"T{item_id} planned though it isn't open ({item and item['status']})")
            continue
        rest = left.get(item_id)
        # a lock is kept whole, as you set it, though less is left (26 Nov: an hour's reading locked, a quarter of it
        # logged; trimming the lock to what's left made other worlds' plans later, so it stays your hour)
        rest = None if rest is not None and locked_minutes(conn, item_id, cut) >= minutes else rest
        # what's being timed keeps its next half hour, with nothing left of it too (§8 rule 2)
        if rest is not None and item_id in timed:
            rest = max(rest, settings["planner"].timer_hold_min)
        if rest is not None and item["amount"] == "fixed" and minutes > rest + 14 + 15 * coarse.get(item_id, 0):
            out.append(f"T{item_id} planned {minutes}m but only {rest}m left")
    for item_id, start, end, _ in future:
        item = items.get(item_id)
        if item is None:
            continue
        if item["due_utc"] and item["firmness"] == "hard" and end > parse_utc(item["due_utc"]) and item_id not in late:
            out.append(f"T{item_id} planned past its due ({world.local(parse_utc(item['due_utc']))}) and not said late")
        # A meal may reach up to MEAL_REACH_MIN outside its window when events fill it (planner/build.meal_room).
        reach = MEAL_REACH_MIN if item["preset"] == "Routine" and MEAL.search(item["title"]) else 0
        # where you locked it, it stays, before its release too ("Locked · won't move"; random worlds, 24 Nov)
        locked = world.conn.execute(
            "SELECT 1 FROM pins WHERE item_id = ? AND kind = 'locked' AND start_utc <= ? AND end_utc > ?",
            [item_id, format_utc(start), format_utc(start)],
        ).fetchone()
        given = any(task == item_id and es <= start < ee for es, ee, _, task in events)  # an event's time, by you
        if item["release_utc"] and start < parse_utc(item["release_utc"]) - reach and not locked and not given:
            out.append(f"T{item_id} planned before its release")
    # What it waits on comes first.
    by_item: dict[int, list[tuple[int, int]]] = {}
    for item_id, start, end, _ in future:
        by_item.setdefault(item_id, []).append((start, end))
    deps = rows(conn, "SELECT item_id, depends_on_id, lag_min FROM dependencies")
    # a project's steps wait by its order and what you made of it ("Any time", picked waits: core/steps.py), not by
    # waits made between them before that (24 Dec: a step made "Any time" was taken for one planned too early)
    parent = {k: i["parent_id"] for k, i in items.items()}
    deps = [d for d in deps if parent[d["item_id"]] is None or parent[d["item_id"]] != parent[d["depends_on_id"]]]
    deps += step_waits(conn, items)
    for dep in deps:
        mine, theirs = by_item.get(dep["item_id"]), by_item.get(dep["depends_on_id"])
        if mine and theirs and min(s for s, _ in mine) < max(e for _, e in theirs) + (dep["lag_min"] or 0):
            # your lock stands, and Friday says it comes first (planner/assemble.py lock_waits)
            said = f"Your lock on {items[dep['item_id']]['title']} ("
            if any(n.startswith(said) for n in json.loads(plan[0]["report"] or "{}").get("notices", [])):
                continue
            out.append(f"T{dep['item_id']} starts before T{dep['depends_on_id']} it waits on is done")
    # Locked pins kept (plans before 27 Oct could wait on a lock they couldn't keep).
    # One past the days the plan covers waits for the plan to reach it.
    zone = settings["time"].timezone
    reach = planning_date(now, zone, day_start) + timedelta(days=settings["time"].horizon_days)
    until = format_utc(planning_day_start_utc(reach, zone, day_start))
    if status != "waiting":
        for pin in rows(conn, "SELECT * FROM pins WHERE kind = 'locked' AND start_utc >= ? AND end_utc <= ?",
                        [format_utc(cut), until]):  # fmt: skip
            got = by_item.get(pin["item_id"], [])
            kept = any(s <= parse_utc(pin["start_utc"]) and e >= parse_utc(pin["end_utc"]) for s, e in got)
            said = any("lock on" in n for n in world.do("status")["notices"])  # a lock the plan said it couldn't keep
            nothing_left = left.get(pin["item_id"]) == 0  # its hours all counted done: there's nothing to lock time for
            if not kept and not said and not nothing_left and items.get(pin["item_id"], {}).get("status") == "todo":
                out.append(f"locked pin of T{pin['item_id']} at {world.local(parse_utc(pin['start_utc']))} not kept")
    return out


def step_waits(conn: sqlite3.Connection, items: dict[int, dict]) -> list[dict]:
    """The waits between each project's open steps, as its page shows them, in the shape of a dependency."""
    chosen, orders = steps.read(kv_get(conn, steps.KEY, {}, 1)), kv_get(conn, "project_order", {}, 1) or {}
    rest = {v for v in (kv_get(conn, "project_rest", {}, 1) or {}).values() if v}  # "More on" is any time
    any_time = set(kv_get(conn, "steps_any_time", [], 1) or []) | rest
    kids: dict[int, dict[int, str]] = {}
    for k, i in items.items():
        if i["parent_id"] is not None and i["status"] == "todo":
            kids.setdefault(i["parent_id"], {})[k] = i["created_utc"]
    return [
        {"item_id": step, "depends_on_id": before, "lag_min": 0}
        for project, ids in kids.items()
        for step, waits in steps.waits_of(steps.listed(ids, orders.get(str(project), ())), chosen, any_time).items()
        for before in waits
    ]


def locked_minutes(conn: sqlite3.Connection, item_id: int, after: int) -> int:
    """Minutes of an item's locks still ahead."""
    return sum(
        max(0, parse_utc(r["end_utc"]) - max(after, parse_utc(r["start_utc"])))
        for r in rows(conn, "SELECT start_utc, end_utc FROM pins WHERE item_id = ? AND kind = 'locked'", [item_id])
    )


def fine_days(conn: sqlite3.Connection) -> int:
    found = rows(conn, "SELECT value FROM settings WHERE user_id = 1 AND key = 'time'")
    return int(json.loads(found[0]["value"]).get("fine_days", 7)) if found else 7


def remaining(world: World) -> dict[int, int]:
    found = world.do("items", status="todo")
    listed = found if isinstance(found, list) else found.get("items", [])
    return {i["id"]: i["remaining_min"] for i in listed if i.get("remaining_min") is not None}


def optional_titles(world: World) -> list[str]:
    rules = json.loads(
        (rows(world.conn, "SELECT value FROM settings WHERE user_id = 1 AND key = 'rules'") or [{"value": "[]"}])[0][
            "value"
        ]
    )
    return [t.lower() for r in rules if r.get("type") == "skippable" for t in r.get("params", {}).get("titles", [])]
