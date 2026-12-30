"""Replanning and its helpers (DESIGN §15.3): solve, check locks, save; `what_if`; provisional placement."""

import json
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from typing import Any

import numpy as np

from friday.api.types import BlockOut
from friday.core.db import begin_write, held
from friday.core.db import joined as in_one_transaction
from friday.core.time import UNIT_MIN, format_local, format_utc, parse_utc, to_local
from friday.engine.construct import prepare_start
from friday.engine.evaluate import evaluate
from friday.engine.executor import provisional_plan
from friday.engine.late_anyway import count_in_full
from friday.engine.problem import Problem
from friday.engine.repair import repair
from friday.engine.scheduler import could_be_less_late, deadline_fallback
from friday.planner.assemble import AssembledPlan, PlannedBlock, late_hours, planned_blocks
from friday.planner.build import BuildInput, build_problem, key_of, scheduler_config
from friday.planner.build import held as slots_of
from friday.planner.learning import learnable
from friday.planner.made import made
from friday.planner.planned_late import remember as remember_late
from friday.planner.prepare import awake_all, away, build_input
from friday.planner.snapshot import PinRow, Snapshot, at_your_weights, due_of, read_snapshot, take_snapshot
from friday.planner.store import current_plan, generation, kv_get, kv_set, last_command, settings_version
from friday.planner.timed import is_sitting

MAX_PIN_CHECKS = 10
MAKING = 0  # no plan's id: one is being made, and comes by itself (page/planner.py)
# A lock is asked about once keeping it makes work this late or more (27 Oct: asked over a minute, "+0.02 h").
ASK_FROM_HOURS = 0.25


# A What if trial solving in this process: the worker waits to start a replan until it's done, as two solves at once
# took each 1.75 times as long, and the trial is what you're waiting on (20 Nov).
TRIAL = threading.Event()


@contextmanager
def trying() -> Iterator[None]:
    TRIAL.set()
    try:
        yield
    finally:
        TRIAL.clear()


def replan(
    conn: sqlite3.Connection,
    now_utc: int,
    user_id: int = 1,
    warm: bool = True,
    reason: str = "replan",
    cancel: np.ndarray | None = None,
) -> int | None:
    """Solve the current state and save the plan; returns its id, or None when a newer plan is already saved."""
    snapshot = take_snapshot(conn, now_utc, user_id)
    assembled = plan_snapshot(snapshot, warm, cancel)
    return save_plan(conn, snapshot, assembled, reason)


def plan_snapshot(snapshot: Snapshot, warm: bool, cancel: np.ndarray | None = None) -> AssembledPlan:
    """The plan keeps your locks; a lock that makes work late is a question in the Inbox (27 Oct: "put that under
    review… in the inbox"), not a plan that waits for an answer while the calendar shows a placeholder."""
    assembled = made(snapshot, warm, cancel)
    conflicts = lock_conflicts(snapshot, assembled)
    if conflicts:
        assembled.report["conflicts"] = conflicts
    return assembled


def save_plan(conn: sqlite3.Connection, snapshot: Snapshot, plan: AssembledPlan, reason: str) -> int | None:
    begin_write(conn, "saving a plan")
    since = time.perf_counter()
    try:
        saved = current_plan(conn, snapshot.user_id)
        if saved is not None and saved["generation"] > plan.generation:
            conn.execute("ROLLBACK")
            return None
        plan_id = write_plan(conn, snapshot, plan, reason, saved)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    held("saving a plan", since)
    return plan_id


def write_plan(
    conn: sqlite3.Connection, snapshot: Snapshot, plan: AssembledPlan, reason: str, saved: dict | None
) -> int:
    """The plan and its blocks written as the current one, in the caller's transaction (`save_plan`, or What if's,
    which is always rolled back)."""
    if plan.status == "current":
        conn.execute(
            "UPDATE plans SET status = 'replaced' WHERE user_id = ? AND status IN ('current', 'waiting')",
            [snapshot.user_id],
        )
        # Used, unless something changed while this was planned: the next replan is for that, and may have been asked
        # for loosely or afresh too (23 Dec, the audit: a second rule changed as the first one's plan was about to be
        # saved had its loosening taken away, so its plan held on to the old one).
        if generation(conn, snapshot.user_id) == plan.generation:
            conn.execute(
                "DELETE FROM kv WHERE user_id = ? AND key IN ('next_stability', 'next_cold')", [snapshot.user_id]
            )
    # Nothing deleted while Friday planned (an add undone, a repeat's times made again) is in the plan: saving its
    # blocks broke in the database, and the plan was lost (23 Dec). The next plan, already asked for, sees the change.
    there = {r[0] for r in conn.execute("SELECT id FROM items WHERE user_id = ?", [snapshot.user_id])}
    late = {k: hours for k, hours in plan.report.get("late_hours", {}).items() if int(k) in there}
    report = plan.report | {"settings_version": plan.settings_version, "late_hours": late}
    plan_id = int(
        conn.execute(
            "INSERT INTO plans (user_id, created_utc, generation, reason, status, stage_values, solve_seconds, "
            "report) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                snapshot.user_id,
                format_utc(snapshot.now_utc),
                plan.generation,
                reason,
                plan.status,
                json.dumps(plan.stage_values),
                plan.seconds,
                json.dumps(report, default=str),
            ],
        ).lastrowid
        or 0
    )
    # The day's past blocks carry over: a replan mustn't lose what was planned earlier. Not while you were asleep or
    # getting ready this morning, nor since tonight's "Done with work" or "Going to bed" (`away`): that didn't happen.
    past = past_blocks(conn, saved, snapshot.now_utc, away(snapshot))
    conn.executemany(
        "INSERT INTO blocks (plan_id, user_id, item_id, start_utc, end_utc, cost, tentative) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (
                plan_id,
                snapshot.user_id,
                b.item_id,
                format_utc(b.start_utc),
                format_utc(b.end_utc),
                json.dumps(b.cost),
                int(b.tentative),
            )
            for b in joined(past, plan.blocks, snapshot)
            if b.item_id in there
        ],
    )
    if plan.status == "current":
        remember_late(conn, snapshot.user_id, late, snapshot.now_utc)
    if plan.status == "current" and saved is not None:
        record_drag(conn, snapshot, json.loads(saved["report"]), report)
    return plan_id


PLAN = ("created_utc", "reason", "stage_values", "solve_seconds", "report")
BLOCK = ("item_id", "start_utc", "end_utc", "cost", "tentative")


def plan_as_sent(conn: sqlite3.Connection, plan: dict[str, Any]) -> dict[str, Any]:
    """A saved plan for your other devices (server/link.py): all but what's this device's own, its number and which of
    its changes it has seen."""
    blocks = conn.execute(f"SELECT {', '.join(BLOCK)} FROM blocks WHERE plan_id = ? ORDER BY start_utc, item_id",
                          [plan["id"]])  # fmt: skip
    return {column: plan[column] for column in PLAN} | {"blocks": [list(b) for b in blocks]}


def take_plan(conn: sqlite3.Connection, plan: dict[str, Any], generation: int, user_id: int = 1) -> int:
    """A plan one of your other devices made of this same week, saved as this one's own: made of the settings as they
    are here, and of all you've done here."""
    own = {"settings_version": settings_version(conn, user_id), "last_command_id": last_command(conn, user_id)}
    report = json.loads(plan["report"]) | own
    with in_one_transaction(conn):
        conn.execute("UPDATE plans SET status = 'replaced' WHERE user_id = ? AND status IN ('current', 'waiting')",
                     [user_id])  # fmt: skip
        conn.execute("DELETE FROM kv WHERE user_id = ? AND key IN ('next_stability', 'next_cold')", [user_id])
        plan_id = int(conn.execute(
            f"INSERT INTO plans (user_id, generation, status, {', '.join(PLAN)}) VALUES (?, ?, 'current', "
            f"{', '.join('?' * len(PLAN))})",
            [user_id, generation, *(({**plan, "report": json.dumps(report)})[c] for c in PLAN)],
        ).lastrowid or 0)  # fmt: skip
        conn.executemany(
            f"INSERT INTO blocks (plan_id, user_id, {', '.join(BLOCK)}) VALUES (?, ?, {', '.join('?' * len(BLOCK))})",
            [[plan_id, user_id, *block] for block in plan["blocks"]],
        )
        remember_late(conn, user_id, report.get("late_hours", {}), parse_utc(plan["created_utc"]))
    return plan_id


def record_drag(conn: sqlite3.Connection, snapshot: Snapshot, before: dict, after: dict) -> None:
    """A block you moved is a comparison your version won (DESIGN §21.1): the plan with your pin against the plan
    before it, by learnable rule. So is starting something other than what was planned right then (`chose_over`):
    your order won. Not right after a pace or rule change: moves then reflect it, not your taste."""
    chosen = {c.get("command_id") for c in kv_get(conn, "order_choices", [], snapshot.user_id) or []}
    moved = any(
        c["actor"] == "you" and (c["command"] == "pin" or (c["command"] == "start" and c["id"] in chosen))
        for c in snapshot.log_since_plan
    )
    if not moved or snapshot.next_stability is not None:
        return
    scale = snapshot.settings["engine"].scale
    rules = learnable(snapshot.settings)

    def features(report: dict) -> str:
        times = report.get("weighed", after.get("weighed", {}))  # one saved before 23 Dec doesn't say: as now
        return json.dumps({"rules": at_your_weights(report.get("rule_totals", {}), rules, scale, times)})

    conn.execute(
        "INSERT INTO comparisons (user_id, asked_utc, plan_a, plan_b, features_a, features_b, answer, answered_utc, "
        "source, dials) VALUES (?, ?, '{}', '{}', ?, ?, 'a', ?, 'drag', '{}')",
        [
            snapshot.user_id,
            format_utc(snapshot.now_utc),
            features(after),
            features(before),
            format_utc(snapshot.now_utc),
        ],
    )


def past_blocks(
    conn: sqlite3.Connection, saved: dict | None, now_utc: int, gone: list[tuple[int, int]] | None = None
) -> list[PlannedBlock]:
    """The previous plan's blocks from the days not closed yet (the last two, or since the night's job last ran when
    the computer was off longer) up to now, cut where the new plan begins (the next quarter hour), less the times you
    were away (`gone`: asleep or getting ready this morning, or since tonight's first tap). The review and the
    assumed-progress rule (§8) still need what was planned earlier."""
    if saved is None:
        return []
    cut = -(-now_utc // UNIT_MIN) * UNIT_MIN
    ran = conn.execute("SELECT last_run_utc FROM job_runs WHERE name = 'nightly'").fetchone()
    last = min(now_utc, parse_utc(ran["last_run_utc"])) if ran and ran["last_run_utc"] else now_utc
    found = conn.execute(
        "SELECT * FROM blocks WHERE plan_id = ? AND start_utc < ? AND end_utc > ?",
        [saved["id"], format_utc(now_utc), format_utc(last - 2 * 1440)],
    ).fetchall()
    return [
        PlannedBlock(r["item_id"], lo, hi, json.loads(r["cost"]), bool(r["tentative"]))
        for r in found
        for lo, hi in awake_all(parse_utc(r["start_utc"]), min(parse_utc(r["end_utc"]), cut), gone or [])
    ]


def joined(past: list[PlannedBlock], future: list[PlannedBlock], snapshot: Snapshot) -> list[PlannedBlock]:
    """A past block and the new plan's block of the same item that starts where it ends are one block, keyed by
    its first start, so a block carried across replans doesn't break into pieces. A timed past block stays apart:
    its session replaces it in the review, and the rest must still be reviewable (§8 rule 1)."""
    following = {(b.item_id, b.start_utc): b for b in future}
    out, used = [], set()
    for block in past:
        after = following.get((block.item_id, block.end_utc))
        if after is not None and after.tentative == block.tentative and not timed(snapshot, block):
            cost = {k: block.cost.get(k, 0) + after.cost.get(k, 0) for k in block.cost.keys() | after.cost.keys()}
            out.append(replace(block, end_utc=after.end_utc, cost=cost))
            used.add(id(after))
        else:
            out.append(block)
    return out + [b for b in future if id(b) not in used]


def timed(snapshot: Snapshot, block: PlannedBlock) -> bool:
    if any(t[0] == block.item_id for t in (*snapshot.alongside, *([snapshot.timer] if snapshot.timer else []))):
        return True
    return any(
        is_sitting(r) and parse_utc(r["start_utc"]) < block.end_utc and parse_utc(r["end_utc"]) > block.start_utc
        for r in snapshot.progress.get(block.item_id, ())
    )


def quick_late(inp: BuildInput, with_fallback: bool) -> tuple[int, dict[int, float]]:
    """The deadlines value and late hours per hard item after construction, repair and (if asked and lateness is
    left) the fallback. Milliseconds without the fallback. In the value each late hour counts in full: a lock can be
    what makes work late whatever the plan, and its hours counted less for that (engine/late_anyway.py) would say the
    lock costs nothing (25 Dec)."""
    problem = build_problem(inp)
    start = prepare_start(problem)
    config = scheduler_config(inp.settings)
    owner = repair(start.c, start.owner, config.repair_steps, config.sampler.seed, config.mending)
    if with_fallback and could_be_less_late(start.c, owner):
        owner, _ = deadline_fallback(start.c, owner, config, np.zeros(1, dtype=np.int64), "what_if", warm=True)
    plan = start.c.plan_from_owner(owner)
    count_in_full(problem)
    evaluation = evaluate(problem, plan)
    return evaluation.stage_values["deadlines"], late_hours(problem, plan, evaluation.over_units)


def what_if(
    inp: BuildInput, change: Callable[[BuildInput], BuildInput], with_fallback: bool = False
) -> dict[int, float]:
    """Extra late hours per item if `change` were applied; writes nothing (§15.3)."""
    _, before = quick_late(inp, with_fallback)
    _, after = quick_late(change(inp), with_fallback)
    extra = {k: round(after.get(k, 0.0) - before.get(k, 0.0), 2) for k in set(before) | set(after)}
    return {k: v for k, v in extra.items() if v > 0}


def with_pins_preferred(pin_ids: set[int] | None) -> Callable[[BuildInput], BuildInput]:
    """A change turning these locked pins (every lock when None) into preferred ones."""

    def change(inp: BuildInput) -> BuildInput:
        pins = [
            replace(p, kind="preferred") if p.kind == "locked" and (pin_ids is None or p.created in pin_ids) else p
            for p in inp.pins
        ]
        return replace(inp, pins=pins)

    return change


def lock_conflicts(snapshot: Snapshot, plan: AssembledPlan) -> list[dict]:
    """Locked pins that make other hard work a quarter hour late or more (§15.3 step 4), each with the work it makes
    later and by how much. The lateness with the lock is the plan's own; without it, the quick estimate's.

    18 Nov (a client's notes): an overdue draft locked at 10:15 was "making other work 164h 15m later" while the plan
    had nothing late but the draft. Both sides were quick estimates, whose construction left work late that the solve
    then placed on time, and the hours were summed over every item, the locked one too: an estimate's misses said as
    the lock's cost. Now only work the plan really has late can be made sooner, and the locked item getting later
    itself, once let go, is taken off what it would save."""
    locked = [p for p in snapshot.pins if p.kind == "locked" and p.end_utc > snapshot.now_utc]
    late = {int(k): float(v) for k, v in plan.report.get("late_hours", {}).items()}
    if not any(k != p.item_id for p in locked for k in late):  # nothing late but what's locked: no lock costs it
        return []
    inp = build_input(snapshot, work_out_spacing=True)  # the snapshot just solved: its spacing is the plan's own
    points, _ = quick_late(inp, with_fallback=False)
    freed_points, _ = quick_late(with_pins_preferred(None)(inp), with_fallback=False)
    if points - freed_points <= snapshot.settings["planner"].lock_conflict_tolerance:
        return []
    titles = {i.id: i.title for i in snapshot.items}
    out = []
    for pin in likeliest(locked, snapshot, late):
        _, freed = quick_late(with_pins_preferred({pin.id})(inp), with_fallback=False)
        sooner = {k: v - freed.get(k, 0.0) for k, v in late.items() if k != pin.item_id}
        later = sum(v - late.get(k, 0.0) for k, v in freed.items() if k != pin.item_id and v > late.get(k, 0.0))
        itself = max(0.0, freed.get(pin.item_id, 0.0) - late.get(pin.item_id, 0.0))
        made = sorted(((k, h) for k, h in sooner.items() if h >= ASK_FROM_HOURS), key=lambda kv: (-kv[1], kv[0]))
        saved = sum(h for _, h in made)
        if made and saved - later - itself >= ASK_FROM_HOURS:
            out.append(
                {
                    "pin_id": pin.id,
                    "item_id": pin.item_id,
                    "title": titles.get(pin.item_id, ""),
                    "start": format_utc(pin.start_utc),
                    "extra_late_hours": round(saved, 2),
                    "later": [{"title": titles.get(k, ""), "hours": round(h, 2)} for k, h in made],
                    "itself_hours": round(itself, 2),
                }
            )
    return out


def likeliest(locked: list[PinRow], snapshot: Snapshot, late: dict[int, float]) -> list[PinRow]:
    """The locks worth trying, MAX_PIN_CHECKS at most: of more, the longest of those before the late work is done, in
    the order they were made (23 Dec, the audit: only the ten oldest were tried, so with more than that ahead, the one
    you'd just made was never asked about, and one on another day was). A project's step goes by its project's due."""
    if len(locked) <= MAX_PIN_CHECKS:
        return locked
    dues = {i.id: due for i in snapshot.items if i.id in late and (due := due_of(snapshot, i)) is not None}
    done_by = max((dues[k] + round(h * 60) for k, h in late.items() if k in dues), default=None)
    near = [p for p in locked if done_by is None or p.start_utc < done_by]
    tried = {p.id for p in sorted(near, key=lambda p: p.start_utc - p.end_utc)[:MAX_PIN_CHECKS]}
    return [p for p in locked if p.id in tried]


def provisional(
    conn: sqlite3.Connection,
    now_utc: int,
    user_id: int,
    changed: set[int],
    moved_from: dict[int, list[tuple[int, int]]] | None = None,
) -> list[BlockOut] | None:
    """The executor's quick placement after a command, in the caller's transaction (§14.6); None until set up.
    `moved_from`: the spans dragged blocks left, by item."""
    placed = placement(conn, now_utc, user_id, changed, moved_from)
    if placed is None:
        return None
    made_at, blocks, shown = placed
    keep_provisional(conn, user_id, made_at, blocks)
    return shown


def placement(
    conn: sqlite3.Connection,
    now_utc: int,
    user_id: int,
    changed: set[int],
    moved_from: dict[int, list[tuple[int, int]]] | None = None,
) -> tuple[int, list[PlannedBlock], list[BlockOut]] | None:
    """The quick placement, read only: the generation it has seen, its blocks, and them as the calendar shows them.
    Kept by `keep_provisional` (the placer writes it apart, so a change made meanwhile doesn't wait on it)."""
    snapshot = read_snapshot(conn, now_utc, user_id)
    if snapshot.settings["time"].timezone is None or snapshot.settings["sleep"] is None:
        return None
    inp = build_input(snapshot)
    problem = build_problem(inp)
    grid = problem.grid
    previous: dict[str, list[int]] = {}
    for block in snapshot.plan_blocks:
        if key_of(block.item_id) in problem.items:
            previous.setdefault(key_of(block.item_id), []).extend(slots_of(grid, block.start_utc, block.end_utc))
    left = {
        key_of(i): {s for lo, hi in spans for s in slots_of(grid, lo, hi)} for i, spans in (moved_from or {}).items()
    }
    first_sitting(problem, {key_of(i) for i in changed}, previous)
    plan = provisional_plan(problem, {k: tuple(v) for k, v in previous.items()}, {key_of(i) for i in changed}, left)
    blocks, _ = planned_blocks(problem, plan, priced=False)
    titles = {i.id: i.title for i in snapshot.items}
    return snapshot.generation, blocks, [block_out(snapshot.settings, b, titles.get(b.item_id, "")) for b in blocks]


FIRST_SITTING = 8  # units, two hours: what's shown at first of work due after the plan's days


def first_sitting(problem: Problem, changed: set[str], previous: dict[str, list[int]]) -> None:
    """Work due after the plan's days shows as what it has already, or one sitting, until the solve gives each week its
    share (23 Dec, the audit: 20 hours due in six weeks showed as three full days, then went)."""
    grid = problem.grid
    for key in sorted(changed & problem.items.keys()):
        item = problem.items[key]
        if item.amount != "fixed" or item.shape == "one_sitting" or (item.due_utc or 0) <= grid.horizon_end:
            continue
        has = sum(int(grid.units[s]) for s in {*previous.get(key, ()), *item.locked, *item.preferred, *item.held})
        item.need = min(item.need, max(has, item.min_chunk, min(FIRST_SITTING, item.max_chunk or FIRST_SITTING)))


def keep_provisional(conn: sqlite3.Connection, user_id: int, made_at: int, blocks: list[PlannedBlock]) -> None:
    """The quick placement kept for the plan view until the solve for this generation lands (`ahead`): a block you
    pinned went back where it was when the calendar refreshed before the replan, then jumped (27 Oct). Not undo data,
    as the generation isn't: an undo places again."""
    kv_set(
        conn,
        "provisional",
        {"generation": made_at, "blocks": [[b.item_id, b.start_utc, b.end_utc, b.pinned, b.tentative] for b in blocks]},
        user_id,
    )


def ahead(conn: sqlite3.Connection, user_id: int, saved: dict | None) -> tuple[int, list[PlannedBlock]] | None:
    """The quick placement made since the saved plan, while its replan hasn't landed: the generation it has seen, and
    its blocks. None when the saved plan is as new. One change behind, it's still nearer than the saved plan (23 Dec,
    the audit: a sync or a job changing something, which places nothing itself, sent the block you'd just moved back to
    its old place until the replan)."""
    kept = kv_get(conn, "provisional", None, user_id)
    if not kept or (saved is not None and saved["generation"] >= kept.get("generation", 0)):
        return None
    return kept["generation"], [
        PlannedBlock(i, start, end, {}, bool(tentative), pinned) for i, start, end, pinned, tentative in kept["blocks"]
    ]


def block_out(settings: dict, block: PlannedBlock, title: str) -> BlockOut:
    tz = settings["time"].timezone
    start, end = format_local(to_local(block.start_utc, tz)), format_local(to_local(block.end_utc, tz))
    return BlockOut(
        key=f"T{block.item_id}@{start}",
        item_id=block.item_id,
        title=title,
        start=start,
        end=end,
        pinned=block.pinned,
        tentative=block.tentative,
        cost=block.cost,
    )  # type: ignore[arg-type]
