"""Plans made-up weeks with the numba search and with the Rust one (search/) and says every week whose plan differs.

    uv run python -m tests.bench.same_search 0 100000 --at-once 6

The suite does the first two dozen (tests/engine/test_rust_search.py); a change to the search is worth a hundred
thousand. A week that differs is made up again from its number."""

import argparse
import os
import time
from concurrent.futures import ProcessPoolExecutor

import pytest

from friday.engine.scheduler import schedule
from tests.engine import rust_search
from tests.engine.configs import fast
from tests.engine.made_up import made_up_week


def differs(seed: int) -> str | None:
    config = fast(steps=4000, seed=seed, fallback=False)
    p = made_up_week(seed)
    try:
        theirs = schedule(p, config)
    except Exception as e:  # noqa: BLE001 — a week neither can plan is the same with either
        theirs = e
    with pytest.MonkeyPatch.context() as patch:
        rust_search.in_place_of_numba(patch)
        try:
            mine = schedule(p, config)
        except Exception as e:  # noqa: BLE001
            mine = e
    if isinstance(theirs, Exception) or isinstance(mine, Exception):
        return None if repr(theirs) == repr(mine) else f"week {seed}: numba {theirs!r:.200}, Rust {mine!r:.200}"
    if theirs.plan == mine.plan and theirs.evaluation.rule_totals == mine.evaluation.rule_totals:
        return None
    return f"week {seed}: costs {theirs.evaluation.stage_values} by numba, {mine.evaluation.stage_values} by Rust"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("first", type=int)
    parser.add_argument("end", type=int)
    parser.add_argument("--at-once", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = parser.parse_args()
    rust_search.library()  # built once, before any of them needs it
    began, found = time.monotonic(), 0
    with ProcessPoolExecutor(args.at_once) as pool:
        for n, said in enumerate(pool.map(differs, range(args.first, args.end), chunksize=8), 1):
            if said:
                found += 1
                print(said, flush=True)
            if n % 1000 == 0:
                print(f"{n} weeks, {found} differ, {time.monotonic() - began:.0f} s", flush=True)
    print(f"{args.end - args.first} weeks planned both ways: {found or 'none'} differ")
    raise SystemExit(1 if found else 0)


if __name__ == "__main__":
    main()
