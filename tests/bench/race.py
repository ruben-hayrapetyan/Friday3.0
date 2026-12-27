"""Ways of searching, side by side on the open weeks (yardstick.py), to tune the planner by. Never the hidden ones.

    PYTHONPATH=src:. uv run python -m tests.bench.race --workers 3 before '{"before":true}' now '{}'

A way is a name and what it changes from the planner as it ships (`before`: as it was before change 6): remake (its
weight), mend (its weight while a start is repaired), sit (its weight while a plan settles round one-sitting work),
steps (a chain's, or by how many to-dos the week has: [[most, cold, warm], ...]), chains, starts, rounds (at most),
fallback, repair (steps), without (steps of the scheduler left out, by name). Each week is planned in a process of its
own on one thread, so the seconds are what one core takes. `--dragged`: planned again after one block of the plan was
dragged a day later, as when you do it on the calendar.
"""

import argparse
import itertools
import json
import multiprocessing
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

import numpy as np

from friday.core.settings import DEFAULTS
from friday.engine import scheduler
from friday.engine.compile import compile_problem
from friday.engine.least import least_lateness
from friday.engine.problem import Problem
from friday.engine.scheduler import SchedulerConfig, StepBudget, prepare_start, schedule
from friday.planner.build import Pin, scheduler_config
from tests.bench.yardstick import MADE, OPEN, Values, values_of, verdict, weeks

# The planner before change 6, as it was on the user's Mac on 24 Dec: written out, so it stays that one.
BEFORE = {"chains": 11, "starts": 3, "rounds": 1, "repair": 400_000, "remake": 0.0, "mend": 0.0, "sit": 0.0,
          "fallback": True,
          "steps": [[20, 300_000, 150_000], [60, 800_000, 300_000], [150, 2_000_000, 600_000]]}  # fmt: skip


def way(change: Mapping[str, Any]) -> SchedulerConfig:
    base = scheduler_config(DEFAULTS, 1)
    if change.get("before"):
        change = BEFORE | {k: v for k, v in change.items() if k != "before"}

    def weights(key: str, given: dict[str, float]) -> dict[str, float]:
        return given | {"remake": change[key]} if key in change else given

    sampler = replace(base.sampler, chains=change.get("chains", base.sampler.chains),
                      seed=change.get("seed", base.sampler.seed),
                      move_weights=weights("remake", base.sampler.move_weights))  # fmt: skip
    budgets = base.step_budgets
    if isinstance(steps := change.get("steps"), int):
        budgets = (StepBudget(10**6, steps, steps),)
    elif steps:  # by how many to-dos the week has: [[most, cold, warm], …]
        budgets = tuple(StepBudget(*given) for given in steps)
    return replace(base, repair_weights=weights("mend", base.mending), settling_weights=weights("sit", base.settling),
                   sampler=sampler, step_budgets=budgets, starts=change.get("starts", base.starts),
                   rounds=change.get("rounds", base.rounds),
                   repair_steps=change.get("repair", base.repair_steps),
                   use_fallback=change.get("fallback", base.use_fallback),
                   fallback_workers=change.get("workers", 4))  # fmt: skip


# What each step of the scheduler that can be left out hands back when it does nothing.
IDLE: dict[str, Callable[..., Any]] = {
    "sittings_placed": lambda c, owner, *rest: owner,
    "dated_first": lambda c, owner, *rest: owner,
    "closed_gaps": lambda c, owner, *rest: owner,
    "meals_first": lambda *given: None,
    "due_order": lambda *given: None,
}


def dragged(name: str) -> Callable[[], Problem]:
    """The week `name` with a plan already, its first block that may be since dragged a day or more later."""
    kind, seed = name.split("-")
    week = MADE[kind](int(seed))
    p = week.build()
    # by the planner before change 6, quickly: the plans people have when they get it, and the same drag every time
    quickly = {"before": True, "fallback": False, "chains": 4, "starts": 2, "steps": 60_000}
    plan, grid = schedule(p, way(quickly)).plan, p.grid
    current = {}
    for key, slots in plan.items():
        spans: list[tuple[int, int]] = []
        for s in slots:
            start, end = int(grid.start[s]), int(grid.end[s])
            spans[-1:] = [(spans[-1][0], end)] if spans and spans[-1][1] == start else [*spans[-1:], (start, end)]
        current[int(key.split(":")[1])] = spans
    pinned = {q.item_id for q in week.pins}
    movable = [(item_id, spans) for item_id, spans in current.items() if item_id not in pinned]
    soonest = sorted((lo, hi, item_id) for item_id, spans in movable for lo, hi in spans)
    for days, (lo, hi, item_id) in itertools.product((1, 2, 3), soonest):
        pin = Pin(item_id, lo + days * 24 * 60, hi + days * 24 * 60, "locked")
        again = replace(week, pins=[*week.pins, pin])
        made = again.build(current)
        if made.items[key := f"item:{item_id}"].locked and key not in prepare_start(made).demoted:
            return lambda again=again: again.build(current)
    raise SystemExit(f"{name}: nothing of its plan can be dragged")


def run(job: tuple[str, dict[str, dict[str, Any]], bool]) -> tuple[str, dict[str, tuple[Values, float, dict]]]:
    name, ways, drag = job
    problem = dragged(name) if drag else dict(weeks(OPEN))[name]
    out = {}
    for label, change in ways.items():
        p = problem()  # afresh: planning may turn a lock into a wish
        left_out = {step: getattr(scheduler, step) for step in change.get("without", ())}
        for step in left_out:
            setattr(scheduler, step, IDLE[step])
        config, began = way(change), time.process_time()
        result = schedule(p, config, warm=drag)
        for step, was in left_out.items():
            setattr(scheduler, step, was)
        out[label] = values_of(result), time.process_time() - began, dict(result.seconds)
    began = time.process_time()
    out["floor"] = (least_lateness(compile_problem(problem())), 0, 0), time.process_time() - began, {}
    return name, out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--only", nargs="*", default=None, help="weeks by the start of their names")
    parser.add_argument("--dragged", action="store_true", help="planned again after one block was dragged")
    parser.add_argument("--json", help="keep the values here")
    parser.add_argument("ways", nargs="+", metavar="NAME CHANGE")
    args = parser.parse_args()
    ways = {n: json.loads(c) for n, c in zip(args.ways[::2], args.ways[1::2], strict=True)}
    names = [n for n, _ in weeks(OPEN) if not args.only or any(n.startswith(o) for o in args.only)]
    if args.dragged:
        names = [n for n in names if n.split("-")[0] in MADE]
    first = next(iter(ways))
    rows: dict[str, Any] = {}
    with multiprocessing.get_context("spawn").Pool(args.workers) as pool:
        for name, out in pool.imap_unordered(run, [(n, ways, args.dragged) for n in names]):
            rows[name] = out
            line = "  ".join(f"{k}: {v[0]} {v[1]:.1f}s" for k, v in out.items())
            print(f"{name:>14} {line}", flush=True)
    for label in [*ways, "floor"]:
        mine, base = [out[label][0] for out in rows.values()], [out[first][0] for out in rows.values()]
        words = [verdict(m, b) for m, b in zip(mine, base, strict=True)]
        late, well = (np.exp(np.mean([np.log1p(m[k]) - np.log1p(b[k]) for m, b in zip(mine, base, strict=True)]))
                      for k in (0, 1))  # fmt: skip
        took = [out[label][1] for out in rows.values()]
        said = ", ".join(f"{words.count(w)} {w}" for w in sorted(set(words)))
        print(f"{label:>10}: {said}; lateness ×{late:.3f}, wellbeing ×{well:.3f}, "
              f"median {np.median(took):.1f}s, most {max(took):.1f}s")  # fmt: skip
    if args.json:
        with open(args.json, "w") as f:
            json.dump(rows, f)


if __name__ == "__main__":
    main()
