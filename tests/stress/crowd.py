"""A crowd of simulated people living in Friday (23 Dec, the user, of the proposed changes: "do the ohter suggestions in
order"). Each is a seed: their habits, and a story of steps made as they go from every command Friday has
(tests/stress/steps.py): what they do, time passing with Friday's own jobs run, and plans made, some with a change
landing while Friday is still planning. After each step what must always hold is checked:

- crash: a command, query or job that breaks, rather than works or says why not
- refusal: something refused changes nothing
- undo: undone at once, everything is as it was before; and the undo undone, as it was after
- add: a plain to-do can be added, whatever you did
- kept: an item is as `add` would accept it
- plan: a plan comes out, and passes harness.plan_issues
- pages: each page's query answers after a plan
- outside: nothing called another computer

A story is a list of steps in JSON, things in it named by the step that made them ([5, "items", 0]: the first item step
5 made), so it plays the same without the steps that don't matter: a fault is cut to its fewest steps (`cut`) and
written as a story. Kept in tests/stress/stories, tests/test_crowd.py lives it from then on.

    PYTHONPATH=src:. uv run python -m tests.stress.crowd --people 0-199 --steps 80 --out DIR [--jobs 6]
    PYTHONPATH=src:. uv run python -m tests.stress.crowd --story FILE

DIR gets report.md (what broke, how often, the fewest steps), stories/ and commands.json (each command's uses and
refusals). Exit 1 if anything broke."""

import argparse
import collections
import contextlib
import json
import logging
import os
import random
import re
import sqlite3
import sys
import time
import traceback
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from friday.commands.registry import PHONE, PHONE_COMMANDS, REGISTRY, run
from friday.core.items import FieldError, validate
from friday.core.rows import item_from_row
from friday.planner.service import plan_snapshot, save_plan
from friday.planner.snapshot import take_snapshot
from friday.planner.store import load_settings
from friday.server.events import Hub
from friday.server.jobs import record, run_due
from tests.stress import harness
from tests.stress.steps import LEFT_OUT, Maker, NothingThere

__all__ = ["replace"]
START = "2026-10-19T09:00"  # a Monday
Step = dict[str, Any]
PAGES = ("status", "now", "plan", "items", "projects", "exams", "inbox", "insights", "week_review", "sleep", "triage",
         "load", "rules", "settings", "vacations", "tips", "meals", "ongoing_projects", "learning", "brief", "calendar",
         "changes", "areas", "review", "questions", "setup", "stats", "phone_snapshot", "notifications", "duplicates",
         "projects_finished", "to_review", "beat_plan")  # fmt: skip
# Written by a plan or the log itself, not by what a command is about, so an undo leaves them.
NOT_UNDONE = {"command_log", "plans", "blocks", "comparisons", "sqlite_sequence", "job_runs"}
PASSING = ("next_stability", "next_cold", "generation", "planned_late", "provisional")
# A right plan soon, not the best one: overloaded weeks otherwise take the slower solver's 15 s, each time.
ENGINE = {"chains": 1, "step_budgets": [{"max_items": 1000, "cold": 8000, "warm": 4000}], "repair_steps": 20_000,
          "fallback_s": 0.3, "fallback_warm_s": 0.2, "fallback_overload_s": 0.4, "fallback_overload_warm_s": 0.3,
          "fallback_workers": 2}  # fmt: skip


@dataclass(frozen=True)
class Person:
    """Habits: how much they do between looks at the clock, how long they're away, whether they use the phone."""

    seed: int
    rare: float  # how often it's something few people do, picked evenly from every command
    away: tuple[int, ...]  # minutes that pass between bouts, by how likely
    phone: float
    start: str = START
    tracks: bool = False  # meals and sleep, tapped as they come


def person_of(seed: int) -> Person:
    rng = random.Random(f"person {seed}")
    away = rng.choice([
        (5, 20, 45, 90, 240, 600),  # there all day
        (15, 60, 180, 720, 1440),  # a look now and then
        (90, 480, 1440, 4320, 10_080),  # gone for days
    ])  # fmt: skip
    start = rng.choice([START, "2026-10-23T22:30", "2026-10-31T15:00", "2027-03-13T11:00", "2026-12-30T08:15"])
    return Person(seed, rng.choice([0.2, 0.5, 0.8]), away, rng.choice([0, 0.1, 0.4]), start, rng.random() < 0.4)


@dataclass
class Fault:
    rule: str
    what: str
    step: int
    signature: str
    trace: str = ""


@dataclass
class Lived:
    steps: list[Step] = field(default_factory=list)
    faults: list[Fault] = field(default_factory=list)
    titles: set[str] = field(default_factory=set)
    used: collections.Counter = field(default_factory=collections.Counter)
    refused: dict[str, collections.Counter] = field(default_factory=dict)
    spent: collections.Counter = field(default_factory=collections.Counter)  # seconds, by what they went to
    slowest: tuple[float, int] = (0.0, 0)  # the longest step, and which it was


Tables = dict[str, set[tuple]]
NAMED = ("items", "series", "areas", "vacations", "meals", "naps", "sleep_marks", "pins", "command_log", "suggestions",
         "comparisons", "event_writes", "source_writes", "sources", "progress")  # fmt: skip


class Life:
    """One person's Friday, a clock moved by hand, and what each step made."""

    def __init__(self, folder: Path, start: str = START, only: str | None = None) -> None:
        self.world = harness.World.fresh(folder, "life", start, horizon_days=7, engine=ENGINE)
        self.conn, self.only = self.world.conn, only
        self.conn.execute("DELETE FROM command_log")  # the setting up isn't theirs to undo
        self.watch = sqlite3.connect(folder / "life.db")  # another reader: it sees when anything is committed
        self.folder, self.hub = folder, Hub()
        self.made: dict[tuple[int, str, int], int] = {}
        self.named: dict[tuple[str, int], tuple[int, str, int]] = {}
        self.seen = {t: self.ids(t) for t in NAMED}
        self.called = len(harness.CALLED)
        self.wrong: set[tuple[int, str]] = set()  # items said to be wrong already
        self.lived, self.n = Lived(), 0
        self.before = self.kept(self.conn)

    # --- a step ---

    def step(self, n: int, step: Step) -> list[Fault]:
        """Live one step; the faults it showed."""
        self.n, began = n, time.perf_counter()
        if "pass" in step:
            self.world.now += int(step["pass"])
            faults = self.jobs(step.get("all", False))
        elif "plan" in step:
            faults = self.plan(step["plan"], step.get("look", False))
        else:
            faults = self.do(step)
        self.world.tz = load_settings(self.conn)["time"].timezone
        self.name_new(n)
        faults += self.outside()
        known = {f.signature for f in self.lived.faults}
        self.lived.faults += [f for f in faults if f.signature not in known]
        self.lived.slowest = max(self.lived.slowest, (time.perf_counter() - began, n))
        return faults

    @contextlib.contextmanager
    def timed(self, on: str) -> Iterator[None]:
        began = time.perf_counter()
        try:
            yield
        finally:
            self.lived.spent[on] += time.perf_counter() - began

    def do(self, step: Step) -> list[Fault]:
        name, given = step["do"], self.resolved(step["input"])
        if given is None:  # about something a step no longer here made
            return []
        spec, before = REGISTRY[name], self.before
        version = self.watch.execute("PRAGMA data_version").fetchone()[0]
        self.lived.used[name] += 1
        try:
            with self.timed(f"do {name}"):
                out = run(self.conn, name, given, now_utc=self.world.now, actor=step.get("as", "you"))
        except (FieldError, ValidationError) as error:
            self.lived.refused.setdefault(name, collections.Counter())[str(error)[:160]] += 1
            if self.watch.execute("PRAGMA data_version").fetchone()[0] != version:
                return [self.fault("refusal", f"{name} was refused, and changed something: {error}")]
            return []
        except Exception as error:  # noqa: BLE001  (a crash is what this looks for)
            return [self.crash(name, error)]
        if not spec.mutates:
            changed = self.watch.execute("PRAGMA data_version").fetchone()[0] != version
            return [self.fault("refusal", f"the query {name} changed something")] if changed else []
        self.before = self.kept(self.conn)
        faults = self.items_kept(name)
        if out.command_id is not None and self.wants("undo"):
            with self.timed("check undo"):
                faults += self.undone(name, out.command_id, before)
        if spec.affects_plan and self.wants("add"):
            with self.timed("check add"):
                faults += self.can_add(name)
        return faults

    def jobs(self, every: bool) -> list[Fault]:
        """Friday's own jobs, as its loop runs them; one that failed says so in job_runs. Those that try many plans
        (which rules clash, what to ask you tonight) only with `every`: seconds each."""
        if not every:
            for name in ("clashes", "questions"):
                record(self.conn, name, self.world.now, 1, None)
        with self.timed("jobs"):
            ran = run_due(self.conn, self.world.now, self.hub, None, self.folder / "backups")
        self.before = self.kept(self.conn)
        failed = self.conn.execute("SELECT name, last_error FROM job_runs WHERE last_status = 'error'").fetchall()
        return [self.fault("crash", f"the job {name} failed: {why}", f"job {name}") for name, why in failed
                if name in ran]  # fmt: skip

    def plan(self, during: list[Step], look: bool) -> list[Fault]:
        """A plan as the worker makes one; what `during` does lands between its look at your week and its save. With
        `look`, every page is opened on it."""
        faults: list[Fault] = []
        for again in range(2):
            snapshot = take_snapshot(self.conn, self.world.now)
            for step in during if not again else []:
                faults += self.do(step)
            try:
                with self.timed("plan"):
                    made = plan_snapshot(snapshot, True)
                saved = save_plan(self.conn, snapshot, made, "crowd")
            except Exception as error:  # noqa: BLE001
                return [*faults, self.crash("planning", error)]
            if saved is not None and not (during and not again):
                break
        self.before = self.kept(self.conn)
        if self.wants("plan"):
            try:
                issues = harness.plan_issues(self.world, made.status)
            except Exception as error:  # noqa: BLE001
                return [*faults, self.crash("checking the plan", error)]
            faults += [self.fault("plan", i) for i in issues]
        with self.timed("check pages"):
            return faults + (self.pages() if look and self.wants("crash") else [])

    # --- what must always hold ---

    def wants(self, rule: str) -> bool:
        return self.only in (None, rule)

    def undone(self, name: str, command_id: int, before: Tables) -> list[Fault]:
        """On a copy: undone at once, all is as before; that undone too, as after."""
        if self.before == before:
            return []
        logged = self.conn.execute("SELECT undo FROM command_log WHERE id = ?", [command_id]).fetchone()
        if name == "undo" or logged is None or logged["undo"] is None:
            return []  # its own undo is checked with what it undid; what leaves nothing to undo offers no Undo
        copy = self.copy()
        try:
            for wanted, said in ((before, "undone at once"), (self.before, "undone and redone")):
                try:
                    back = run(copy, "undo", {"command_id": command_id}, now_utc=self.world.now, provisional=False)
                except FieldError as error:
                    return [self.fault("undo", f"{name} {said} was refused: {error}")]
                except Exception as error:  # noqa: BLE001
                    return [self.crash(f"undo of {name}", error)]
                now = self.kept(copy)
                wrong = sorted(t for t in now if now[t] != wanted.get(t))
                if wrong:
                    rows = {t: (sorted(map(str, wanted[t] - now[t]))[:2], sorted(map(str, now[t] - wanted[t]))[:2])
                            for t in wrong}  # fmt: skip
                    return [self.fault("undo", f"{name} {said} left {', '.join(wrong)} otherwise: {rows}"[:900],
                                       f"{name} {said} {wrong}")]  # fmt: skip
                command_id = back.command_id or 0
        finally:
            copy.close()
        return []

    def can_add(self, name: str) -> list[Fault]:
        copy = self.copy()
        try:
            run(copy, "add", {"title": "A plain to-do"}, now_utc=self.world.now, provisional=False)
        except FieldError as error:
            return [self.fault("add", f"after {name} a plain to-do can't be added: {error}")]
        except Exception as error:  # noqa: BLE001
            return [self.crash("add of a plain to-do", error)]
        finally:
            copy.close()
        return []

    def items_kept(self, name: str) -> list[Fault]:
        """Said once an item, by the step that left it so: one mistake is one fault, not one at every step after it."""
        new: list[Fault] = []
        for row in self.conn.execute("SELECT * FROM items WHERE status = 'todo' ORDER BY id DESC LIMIT 60"):
            try:
                validate(item_from_row(dict(row)))
            except FieldError as error:
                if (row["id"], str(error)) not in self.wrong:
                    self.wrong.add((row["id"], str(error)))
                    new.append(self.fault("kept", f"{name} left an item `add` wouldn't take: {error}"))
        return new[:1]

    def pages(self) -> list[Fault]:
        faults = []
        for name in PAGES:
            try:
                run(self.conn, name, {}, now_utc=self.world.now)
            except (FieldError, ValidationError):
                continue
            except Exception as error:  # noqa: BLE001
                faults.append(self.crash(f"the page's {name}", error))
        return faults

    def outside(self) -> list[Fault]:
        new, self.called = harness.CALLED[self.called :], len(harness.CALLED)
        return [self.fault("outside", f"called {host}") for host in dict.fromkeys(new)]

    # --- names, copies, faults ---

    def ids(self, table: str) -> set[int]:
        return {r[0] for r in self.conn.execute(f"SELECT rowid FROM {table}")}

    def name_new(self, n: int) -> None:
        """Every row this step made gets its name: the step, its table, its place among them."""
        for table in NAMED:
            now = self.ids(table)
            for place, row in enumerate(sorted(now - self.seen[table])):
                self.made[(n, table, place)] = row
                self.named[(table, row)] = (n, table, place)
            self.seen[table] = now

    def resolved(self, value: Any) -> Any:
        """A step's input with each name replaced by the row's id here; None when there is no such row."""
        if isinstance(value, dict):
            if set(value) == {"made"}:
                n, table, place = value["made"]
                return self.made.get((n, table, place))
            out = {k: self.resolved(v) for k, v in value.items()}
            return None if any(v is None and value[k] is not None for k, v in out.items()) else out
        if isinstance(value, list):
            found = [self.resolved(v) for v in value]
            return None if any(v is None for v in found) else found
        return value

    def copy(self) -> sqlite3.Connection:
        copy = sqlite3.connect(":memory:", isolation_level=None)
        self.conn.backup(copy)
        copy.row_factory = sqlite3.Row
        copy.execute("PRAGMA foreign_keys = ON")
        return copy

    @staticmethod
    def kept(conn: sqlite3.Connection) -> Tables:
        names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        out = {t: set(map(tuple, conn.execute(f"SELECT * FROM {t}"))) for t in names if t not in NOT_UNDONE}
        out["kv"] = {r for r in out["kv"] if r[1] not in PASSING}
        return out

    def crash(self, doing: str, error: Exception) -> Fault:
        if self.conn.in_transaction:
            self.conn.execute("ROLLBACK")
        frames = [f for f in traceback.extract_tb(error.__traceback__) if "/friday/" in f.filename]
        where = f"{Path(frames[-1].filename).name}:{frames[-1].name}" if frames else "?"
        return self.fault("crash", f"{doing}: {type(error).__name__}: {error}"[:500], f"{type(error).__name__} {where}",
                          "".join(traceback.format_exception(error))[-3000:])  # fmt: skip

    def fault(self, rule: str, what: str, signature: str | None = None, trace: str = "") -> Fault:
        return Fault(rule, what, self.n, f"{rule}: {signature or same(what)}", trace)


def same(what: str) -> str:
    """What a fault says without its numbers and names, so the same one in two lives is one."""
    return re.sub(r"\d[\d:T.-]*", "N", re.sub(r"'[^']*'|\"[^\"]*\"|“[^”]*”", "…", what))[:160]


def told(life: Life, table_of: dict[str, str], value: Any, path: str = "") -> Any:
    """An input with each id it names written as the step that made it, so the story can lose steps."""
    if isinstance(value, dict):
        return {k: told(life, table_of, v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [told(life, table_of, v, path) for v in value]
    if isinstance(value, int) and not isinstance(value, bool) and (path in table_of):
        made = life.named.get((table_of[path], value))
        return {"made": list(made)} if made else value
    return value


def tables_named(name: str) -> dict[str, str]:
    """Which table each id in a command's input is in."""
    from tests.stress.steps import WHOSE

    out = dict.fromkeys(("id", "ids", "item_id", "item_ids", "task_id", "parent_id", "depends_on_id", "after", "keep",
                         "drop", "from_id", "last_id"), "items")  # fmt: skip
    for path, whose in WHOSE.items():
        command, of = path.split(".")
        if command == name:
            out[of] = "series" if "FROM series" in whose else "items" if " " in whose or "_item" in whose else whose
    return out


def next_step(life: Life, maker: Maker, person: Person, rng: random.Random, n: int) -> Step:
    maker.conn, maker.now, maker.tz = life.conn, life.world.now, life.world.tz
    dice = rng.random()
    if person.tracks and n < 2:
        key, least = (("sleep_tracking", "min_nights"), ("meal_tracking", "min_days"))[n]
        return {"do": "settings_set", "input": {"key": key, "value": {"on": True, least: 2}}}
    if n < 4 or (n < 12 and dice < 0.6):  # first they put in what they have
        return doing(life, maker, rng, person, rng.choice(["add", "add", "add", "series_add", "ongoing_add"]))
    if dice < 0.25:
        return {"pass": rng.choice(person.away)} | ({"all": True} if rng.random() < 0.05 else {})
    if dice < 0.4:
        during = []
        if rng.random() < 0.3:
            during = [doing(life, maker, rng, person) for _ in range(rng.choice([1, 1, 2]))]
        return {"plan": during} | ({"look": True} if rng.random() < 0.25 else {})
    return doing(life, maker, rng, person)


USUAL = ("add", "add", "add", "edit", "edit", "done", "done", "start", "start", "stop", "stop", "drop", "skip", "pin",
         "pin", "unpin", "progress", "undo", "undo", "reopen", "log", "shove", "rule_add", "series_add", "series_edit",
         "settle", "event_choice", "meal_start", "meal_end", "review_task", "vacation_add", "settings_set")  # fmt: skip
EVERY = tuple(sorted(set(REGISTRY) - set(LEFT_OUT)))


def doing(life: Life, maker: Maker, rng: random.Random, person: Person, name: str | None = None) -> Step:
    for _ in range(20):  # what's about something they have none of isn't for them today
        try:
            return done_by(life, maker, rng, person, name)
        except NothingThere:
            continue
    return {"pass": 15}


def done_by(life: Life, maker: Maker, rng: random.Random, person: Person, name: str | None) -> Step:
    by_phone = rng.random() < person.phone
    if name is None:
        name = rng.choice(EVERY if rng.random() < person.rare else USUAL)
        if by_phone and name not in PHONE_COMMANDS:
            name = rng.choice(sorted(PHONE_COMMANDS))
    given = maker.input(name)
    step: Step = {"do": name, "input": told(life, tables_named(name), given)}
    return step | ({"as": PHONE} if by_phone and name in PHONE_COMMANDS else {})


def live(person: Person, steps: int, until: float | None = None) -> Lived:
    """One person's life, its story made as it goes, with each different fault it met; a fault doesn't end it."""
    with harness.isolated() as folder:
        life = Life(folder, person.start)
        rng = random.Random(person.seed)
        maker = Maker(rng, life.world.do)
        for n in range(steps):
            step = next_step(life, maker, person, rng, n)
            life.lived.steps.append(step)
            life.step(n, step)
            if logged := os.environ.get("CROWD_TRACE"):
                with open(f"{logged}/{person.seed}.txt", "a") as out:
                    print(f"{life.lived.slowest[0]:6.1f} {n} {json.dumps(step)[:300]}", file=out)
            if until is not None and time.monotonic() > until:
                break
        return life.lived


def play(story: list[Step], start: str = START, fault: Fault | None = None) -> Lived:
    """A story told before, lived again from an empty Friday; with a `fault`, until that one shows, looking for its
    kind only."""
    with harness.isolated() as folder:
        life = Life(folder, start, fault.rule if fault else None)
        for n, step in enumerate(story):
            life.lived.steps.append(step)
            shown = {f.signature for f in life.step(n, step)}
            if fault and fault.signature in shown:
                break
        life.lived.titles = {r[0] for r in life.conn.execute("SELECT title FROM items WHERE status = 'todo'")}
        return life.lived


def cut(story: list[Step], fault: Fault, start: str = START, seconds: float = 60) -> list[Step]:
    """The fewest steps that still show the same fault: ever smaller parts are left out while it stays."""
    end = time.monotonic() + seconds

    def shows(keep: list[int]) -> bool:
        return any(f.signature == fault.signature for f in play(told_by(story, keep), start, fault).faults)

    keep = list(range(min(fault.step + 1, len(story))))
    # First what's seldom to blame, all at once: the pages opened, and every plan but the last.
    looks = [n for n in keep[:-1] if "do" in story[n] and not REGISTRY[story[n]["do"]].mutates]
    for idle in (looks, [n for n in keep[:-1] if story[n].get("plan") == []]):
        without = [n for n in keep if n not in idle]
        if len(without) < len(keep) and shows(without):
            keep = without
    size = max(1, len(keep) // 2)
    while time.monotonic() < end:
        smaller, at = False, 0
        while at < len(keep) and time.monotonic() < end:
            without = keep[:at] + keep[at + size :]
            if without and shows(without):
                keep, smaller = without, True
            else:
                at += size
        if size == 1 and not smaller:
            break
        size = size if smaller and size == 1 else max(1, size // 2)
    return told_by(story, keep)


def told_by(story: list[Step], keep: list[int]) -> list[Step]:
    """The story with only these steps, the names in it moved to where each step now is."""
    now_at = {old: new for new, old in enumerate(keep)}

    def moved(value: Any) -> Any:
        if isinstance(value, dict):
            if set(value) == {"made"}:
                n, *rest = value["made"]
                return {"made": [now_at.get(n, -1), *rest]}
            return {k: moved(v) for k, v in value.items()}
        return [moved(v) for v in value] if isinstance(value, list) else value

    return [moved(story[n]) for n in keep]


def one_life(seed: int, steps: int, until: float) -> tuple[int, Person, Lived]:
    person = person_of(seed)
    try:
        return seed, person, live(person, steps, until)
    except Exception as error:  # noqa: BLE001  (the crowd's own mistake: said, not lost)
        lived = Lived()
        lived.faults.append(Fault("crowd", f"{type(error).__name__}: {error}", 0, f"crowd: {type(error).__name__}",
                                  traceback.format_exc()[-3000:]))  # fmt: skip
        return seed, person, lived


def smallest(story: list[Step], fault: Fault, start: str, seconds: float) -> list[Step]:
    return story if fault.rule == "crowd" else cut(story, fault, start, seconds)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--people", default="0-99")
    parser.add_argument("--steps", type=int, default=80)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    parser.add_argument("--seconds", type=float, default=600, help="no new life after this long")
    parser.add_argument("--cut", type=float, default=90, help="at most this many seconds cutting each fault's story")
    parser.add_argument("--story", type=Path, help="live one story instead, and say what it shows")
    args = parser.parse_args()
    if args.story:
        told_ = json.loads(args.story.read_text())
        faults = play(told_["steps"], told_.get("start", START)).faults
        print("\n".join(f"{f.rule} at step {f.step}: {f.what}\n{f.trace}" for f in faults) or "lived without a fault")
        return 1 if faults else 0
    first, _, last = args.people.partition("-")
    seeds = range(int(first), int(last or first) + 1)
    logging.disable(logging.CRITICAL)  # each refusal and crash is in the report, once
    play([{"do": "add", "input": {"title": "Essay", "duration_min": 60}}, {"plan": []}])  # compiles the planner once
    until, began = time.monotonic() + args.seconds, time.monotonic()
    lives: list[tuple[int, Person, Lived]] = []
    with ProcessPoolExecutor(args.jobs) as pool:
        for done in as_completed([pool.submit(one_life, s, args.steps, until) for s in seeds]):
            lives.append(done.result())
        lives.sort(key=lambda x: x[0])
        found: dict[str, list[tuple[int, Person, Lived, Fault]]] = collections.defaultdict(list)
        for seed, person, lived in lives:
            for f in lived.faults:
                found[f.signature].append((seed, person, lived, f))
        order = sorted(found, key=lambda s: -len(found[s]))
        best = {s: min(found[s], key=lambda x: x[3].step) for s in order}
        cuts = {s: pool.submit(smallest, best[s][2].steps, best[s][3], best[s][1].start, args.cut) for s in order}
        short = {s: c.result() for s, c in cuts.items()}
    write(args.out, lives, found, order, best, short, time.monotonic() - began)
    return 1 if found else 0


def write(out: Path | None, lives: list, found: dict, order: list[str], best: dict, short: dict, took: float) -> None:
    used, refused = collections.Counter(), collections.defaultdict(collections.Counter)
    for _, _, lived in lives:
        used += lived.used
        for name, why in lived.refused.items():
            refused[name] += why
    steps = sum(len(x[2].steps) for x in lives)
    met = sum(bool(x[2].faults) for x in lives)
    lines = [f"# The crowd: {len(lives)} people, {steps} steps, {took:.0f} s", ""]
    lines += [f"{met} lives met a fault; {len(order)} different faults.", ""]
    for s in order:
        seed, _, _, f = best[s]
        lines += [f"## {len(found[s])}× {f.rule}: {f.what}", f"people {[x[0] for x in found[s]][:12]}", "", "```json",
                  *(json.dumps(x, ensure_ascii=False) for x in short[s]), "```", ""]  # fmt: skip
        if f.trace:
            lines += ["```", *f.trace.splitlines()[-12:], "```", ""]
    spent = sum((x[2].spent for x in lives), collections.Counter())
    lines += ["## Where the time went", *(f"- {what}: {s:.0f} s" for what, s in spent.most_common(12)), ""]
    lines += ["The slowest steps:"]
    for seconds, seed, step in sorted(((x[2].slowest[0], x[0], x[2].steps[x[2].slowest[1]]) for x in lives
                                       if x[2].steps), key=lambda x: -x[0])[:5]:  # fmt: skip
        lines.append(f"- {seconds:.1f} s, person {seed}: `{json.dumps(step, ensure_ascii=False)[:200]}`")
    print("\n".join(lines))
    if out is None:
        return
    (out / "stories").mkdir(parents=True, exist_ok=True)
    (out / "report.md").write_text("\n".join(lines))
    for n, s in enumerate(order):
        _, person, _, f = best[s]
        name = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]
        (out / "stories" / f"{n:02d}-{name}.json").write_text(
            json.dumps({"fault": asdict(f), "start": person.start, "steps": short[s]}, ensure_ascii=False, indent=1)
        )
    never = sorted(set(EVERY) - set(used))
    (out / "commands.json").write_text(json.dumps(
        {"never used": never, "used": {n: [c, sum(refused[n].values()), refused[n].most_common(3)]
                                       for n, c in used.most_common()}}, ensure_ascii=False, indent=1))  # fmt: skip


if __name__ == "__main__":
    sys.exit(main())
