"""The yardstick of the planner for the worst weeks (change 6, chosen 23 Dec): 60 weeks no planner is tuned on, each
planned by the planner of 24 Dec for ten minutes. A new planner may never be later than that on any of them.

    PYTHONPATH=src:. uv run python -m tests.bench.yardstick measure --minutes 10   # the ten-minute plans, kept
    PYTHONPATH=src:. uv run python -m tests.bench.yardstick compare                # the planner as it is, beside them

Tune on the open weeks (`--open`), which are made the same way from other seeds; look at the hidden ones only to judge.
The plans themselves are kept (tests/bench/yardstick.json), so they're scored by today's rules, not by those they were
made under; one a wall now forbids is said, not counted.
"""

import argparse
import json
import os
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from friday.core.settings import DEFAULTS
from friday.core.time import parse_local, to_utc
from friday.engine.checker import check
from friday.engine.compile import compile_problem
from friday.engine.evaluate import evaluate
from friday.engine.problem import STAGES, Problem
from friday.engine.sampler import LATE_TOLERANCE
from friday.engine.scheduler import Schedule, SchedulerConfig, StepBudget, schedule
from friday.planner.build import Dependency, scheduler_config
from tests.bench.generator import (
    MONDAY,
    Maker,
    Scenario,
    fragmented,
    many_one_sitting,
    overload,
    reference_instance,
    scale_load,
    tight_deadlines,
)

KEPT = Path(os.environ.get("YARDSTICK") or Path(__file__).with_name("yardstick.json"))
HIDDEN, OPEN = range(9000, 9010), range(100, 105)  # seeds: ten hidden weeks of each kind, five to tune on
KINDS = ("student", "worker", "parent", "shift", "shift")  # sim/people.py's; the second shift worker freelances


def overloaded(seed: int) -> Scenario:
    """Half as much work again as there is time for."""
    return overload(seed, n=24 + seed % 5 * 6, load=1.3 + 0.1 * (seed % 4))


def chains(seed: int) -> Scenario:
    """Two chains of ten and twelve to-dos that wait on each other, due one after the other, in a full week."""
    sc = reference_instance(12, seed, load=0.5, pins=0, deps=2)
    rng = np.random.default_rng(seed + 5)
    make = Maker("UTC", MONDAY, max(i.id for i in sc.items) + 1)
    for length in (10, 12):
        previous = None
        for k in range(length):
            day = min(12, 2 + k * 10 // length + int(rng.integers(0, 2)))
            step = make.item("assignment", f"step-{length}-{k}", duration_units=int(rng.integers(3, 9)),
                             due_utc=make.at(day, "23:59"), importance=int(rng.integers(1, 6)))  # fmt: skip
            if previous is not None:
                sc.dependencies.append(Dependency(step.id, previous.id, 1.0, 0))
            sc.items.append(step)
            previous = step
    scale_load(sc, 0.95 + 0.1 * (seed % 4))
    sc.name = f"chains-s{seed}"
    return sc


def sittings(seed: int) -> Scenario:
    """Thirty-odd to-dos for one sitting each, of one to three hours, in a week full to the brim."""
    sc = many_one_sitting(seed, n=28 + seed % 4 * 4)
    rng = np.random.default_rng(seed + 6)
    for item in sc.items:
        if item.preset == "Errand" and rng.random() < 0.4:
            item.duration_units = int(rng.integers(6, 13))
    scale_load(sc, 0.5 + 0.1 * (seed % 3))
    return sc


def broken(seed: int) -> Scenario:
    """Days in pieces of half an hour to an hour, with as much work as they hold."""
    sc = fragmented(seed, n=22 + seed % 3 * 5)
    scale_load(sc, 0.85 + 0.1 * (seed % 4))
    return sc


def tight(seed: int) -> Scenario:
    """More due in the first three days than they hold, if barely."""
    return tight_deadlines(seed, n=12 + seed % 4 * 3, fill=0.95 + 0.05 * (seed % 4))


MADE: dict[str, Callable[[int], Scenario]] = {
    "overload": overloaded, "chains": chains, "sittings": sittings, "broken": broken, "tight": tight,
}  # fmt: skip


def a_persons(seed: int) -> Problem:
    """An overloaded person's first week (sim/people.py), through the same commands as the app."""
    from friday.planner.snapshot import take_snapshot  # noqa: PLC0415 (the generated weeks need none of the app)
    from friday.planner.solve import prepared_problem  # noqa: PLC0415
    from friday.sim.first_evening import open_student  # noqa: PLC0415
    from friday.sim.people import person  # noqa: PLC0415

    kind = seed % len(KINDS)
    who = person(f"week{seed}", f"Week{seed} Person", KINDS[kind], "overloaded", kind == 4, seed % 7)  # type: ignore[arg-type]
    now = to_utc(parse_local(f"{date(2026, 10, 19)}T09:00"), "America/New_York")
    with tempfile.TemporaryDirectory() as folder:
        os.environ["FRIDAY_CONFIG"] = f"{folder}/friday.toml"
        conn = open_student(Path(folder) / "friday.db", who, now)
        try:
            return prepared_problem(take_snapshot(conn, now), work_out_spacing=True)[1]
        finally:
            conn.close()


def weeks(seeds: Sequence[int]) -> Iterator[tuple[str, Callable[[], Problem]]]:
    for kind, make in MADE.items():
        for seed in seeds:
            yield f"{kind}-{seed}", lambda make=make, seed=seed: make(seed).build()
    for seed in seeds:
        yield f"person-{seed}", lambda seed=seed: a_persons(seed)


Values = tuple[int, int, int]


def values_of(result: Schedule) -> Values:
    return tuple(result.stage_values[s] for s in STAGES)  # type: ignore[return-value]


def patient(threads: int) -> SchedulerConfig:
    """The planner as it was on 24 Dec, before change 6 (11 chains, as on the user's Mac, three starts, no big
    move), with four times its tries and a minute of CP-SAT. Written out, so it stays that planner."""
    config = scheduler_config(DEFAULTS, threads)
    sampler = replace(config.sampler, chains=11, move_weights=config.sampler.move_weights | {"remake": 0.0})
    tries = ((20, 300_000), (60, 800_000), (150, 2_000_000))
    budgets = tuple(StepBudget(most, 4 * cold, 2 * cold) for most, cold in tries)
    return replace(config, sampler=sampler, repair_weights=None, settling_weights=None, starts=3, rounds=1,
                   repair_steps=400_000, step_budgets=budgets,
                   use_fallback=True, fallback_threshold=60, fallback_s=60.0, fallback_overload_s=60.0,
                   fallback_workers=threads)  # fmt: skip


def longest(problem: Problem, seconds: float, threads: int) -> tuple[Schedule, int]:
    """The best plan of as many fresh searches as fit in `seconds`, each with its own seeds, and how many there were."""
    base, cancel = patient(threads), np.zeros(1, dtype=np.int64)
    stop = threading.Timer(seconds, lambda: cancel.__setitem__(0, 1))
    stop.daemon = True
    stop.start()
    best: Schedule | None = None
    tries, until = 0, time.monotonic() + seconds
    while best is None or time.monotonic() < until:
        config = replace(base, sampler=replace(base.sampler, seed=base.sampler.seed + 7919 * tries))
        found = schedule(problem, config, cancel=cancel)
        tries += 1
        if best is None or values_of(found) < values_of(best):
            best = found
    stop.cancel()
    return best, tries


def runs(slots: Sequence[int]) -> list[list[int]]:
    """Slots as first-and-last pairs, to keep a plan in a few lines."""
    out: list[list[int]] = []
    for s in sorted(slots):
        if out and out[-1][1] == s - 1:
            out[-1][1] = s
        else:
            out.append([int(s), int(s)])
    return out


def scored(problem: Problem, kept: Mapping[str, Any]) -> tuple[Values | None, str]:
    """A kept plan by the rules as they are now; none, and why, when it can't stand any more."""
    plan = {key: tuple(s for a, b in spans for s in range(a, b + 1)) for key, spans in kept["plan"].items()}
    if kept["slots"] != problem.grid.S or not set(plan) <= set(problem.items):
        return None, "the week is made differently now"
    if broken_walls := check(problem, plan):
        return None, f"a wall forbids it now: {broken_walls[0]}"
    now = evaluate(problem, {**dict.fromkeys(problem.items, ()), **plan}).stage_values
    return tuple(now[s] for s in STAGES), ""  # type: ignore[return-value]


def verdict(mine: Values, kept: Values) -> str:
    """How a plan stands beside the ten-minute one: later is the one thing that may never be."""
    if mine[0] > kept[0] * (1 + LATE_TOLERANCE):
        return "LATER"
    if kept[0] > mine[0] * (1 + LATE_TOLERANCE):
        return "less late"
    return "as late" if mine[0] else "on time"


def commit() -> str:
    said = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False)
    return said.stdout.strip() or os.environ.get("FRIDAY_COMMIT", "?")


def measure(chosen: Sequence[tuple[str, Callable[[], Problem]]], seconds: float, at_once: int, threads: int) -> None:
    done: dict[str, Any] = json.loads(KEPT.read_text()) if KEPT.exists() else {}
    lock = threading.Lock()

    def one(name: str, make: Callable[[], Problem]) -> None:
        with lock:
            problem = make()
        result, tries = longest(problem, seconds, threads)
        kept = {"values": values_of(result), "late": len(result.evaluation.deadline_misses), "tries": tries,
                "seconds": round(seconds), "commit": commit(), "slots": problem.grid.S,
                "plan": {k: runs(v) for k, v in result.plan.items() if v}}  # fmt: skip
        with lock:
            done[name] = kept
            KEPT.write_text(json.dumps(dict(sorted(done.items())), separators=(",", ":")) + "\n")
            print(
                f"{name:>14}: {kept['values']} late {kept['late']} of {len(problem.items)}, {tries} tries", flush=True
            )

    with ThreadPoolExecutor(at_once) as pool:
        list(pool.map(lambda week: one(*week), [w for w in chosen if w[0] not in done]))


def compare(chosen: Sequence[tuple[str, Callable[[], Problem]]], threads: int | None) -> bool:
    """The planner as it is, once a week, beside the ten-minute plans. True when it's never later."""
    done, config = json.loads(KEPT.read_text()), scheduler_config(DEFAULTS, threads)
    said: dict[str, int] = {}
    seconds: list[float] = []
    for name, make in chosen:
        if name not in done:
            continue
        problem = make()
        kept, why = scored(problem, done[name])
        compile_problem(problem)
        cpu, clock = time.process_time(), time.perf_counter()
        result = schedule(problem, config)
        cpu, clock = time.process_time() - cpu, time.perf_counter() - clock
        mine = values_of(result)
        word = verdict(mine, kept) if kept else "unjudged"
        said[word] = said.get(word, 0) + 1
        seconds.append(clock)
        print(f"{name:>14}: {word:>9}  {clock:5.1f}s {cpu:6.1f}cpu  mine {mine}  ten minutes {kept or why}", flush=True)
    print(f"{said}; seconds: median {np.median(seconds):.1f}, worst {max(seconds):.1f}")
    return "LATER" not in said


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("what", choices=("measure", "compare"))
    parser.add_argument("--minutes", type=float, default=10)
    parser.add_argument("--at-once", type=int, default=1, help="weeks measured side by side")
    parser.add_argument("--threads", type=int, default=None)
    parser.add_argument("--open", action="store_true", help="the weeks to tune on, not the hidden ones")
    parser.add_argument("--only", nargs="*", help="weeks by name, or by the start of it")
    args = parser.parse_args()
    chosen = [w for w in weeks(OPEN if args.open else HIDDEN)
              if not args.only or any(w[0].startswith(o) for o in args.only)]  # fmt: skip
    if args.what == "measure":
        measure(chosen, args.minutes * 60, args.at_once, args.threads or 2)
    elif not compare(chosen, args.threads):
        raise SystemExit("later than the ten-minute plan")


if __name__ == "__main__":
    main()
