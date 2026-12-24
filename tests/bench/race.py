"""Ways of searching, side by side on the open weeks (yardstick.py), to tune the planner by. Never the hidden ones.

    PYTHONPATH=src:. uv run python -m tests.bench.race --workers 3 today '{}' new '{"remake":0.2,"fallback":false}'

A way is a name and what it changes: remake (its weight), mend (its weight while a start is repaired), steps (a
chain), chains, starts, fallback, repair (steps). Each week is planned in a process of its own on one thread, so the
seconds are what one core takes.
"""

import argparse
import json
import multiprocessing
import time
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

import numpy as np

from friday.core.settings import DEFAULTS
from friday.engine.compile import compile_problem
from friday.engine.least import least_lateness
from friday.engine.scheduler import SchedulerConfig, StepBudget, schedule
from friday.planner.build import scheduler_config
from tests.bench.yardstick import OPEN, values_of, verdict, weeks


def way(change: Mapping[str, Any]) -> SchedulerConfig:
    base = scheduler_config(DEFAULTS, 1)
    sampler = replace(base.sampler, chains=change.get("chains", 11), seed=change.get("seed", base.sampler.seed),
                      move_weights=base.sampler.move_weights | {"remake": change.get("remake", 0.0)})  # fmt: skip
    budgets = (StepBudget(10**6, change["steps"], change["steps"]),) if "steps" in change else base.step_budgets
    mending = base.sampler.move_weights | {"remake": change["mend"]} if "mend" in change else None
    return replace(base, repair_weights=mending, sampler=sampler, step_budgets=budgets,
                   starts=change.get("starts", base.starts), repair_steps=change.get("repair", base.repair_steps),
                   use_fallback=change.get("fallback", True), fallback_workers=change.get("workers", 4))  # fmt: skip


def run(job: tuple[str, dict[str, dict[str, Any]]]) -> tuple[str, dict[str, tuple[tuple[int, int, int], float, dict]]]:
    name, ways = job
    problem = dict(weeks(OPEN))[name]
    out = {}
    for label, change in ways.items():
        p = problem()  # afresh: planning may turn a lock into a wish
        config, began = way(change), time.process_time()
        result = schedule(p, config)
        out[label] = values_of(result), time.process_time() - began, dict(result.seconds)
    began = time.process_time()
    out["floor"] = (least_lateness(compile_problem(problem())), 0, 0), time.process_time() - began, {}
    return name, out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--only", nargs="*", default=None, help="weeks by the start of their names")
    parser.add_argument("--json", help="keep the values here")
    parser.add_argument("ways", nargs="+", metavar="NAME CHANGE")
    args = parser.parse_args()
    ways = {n: json.loads(c) for n, c in zip(args.ways[::2], args.ways[1::2], strict=True)}
    names = [n for n, _ in weeks(OPEN) if not args.only or any(n.startswith(o) for o in args.only)]
    first = next(iter(ways))
    rows: dict[str, Any] = {}
    with multiprocessing.get_context("spawn").Pool(args.workers) as pool:
        for name, out in pool.imap_unordered(run, [(n, ways) for n in names]):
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
