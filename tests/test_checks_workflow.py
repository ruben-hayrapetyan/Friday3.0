"""GitHub's checks (.github/workflows/checks.yml) can pass (6 Dec: on the last pull request, 1 Dec, all three jobs
failed on code that passed here).

- python stopped at `ruff format --check`: two files weren't formatted, and `ruff check` had five findings behind it.
  The Python tests didn't look, so only scripts/check.sh, run whole, would have said so: now they do.
- web stopped at "Error: spawn uv ENOENT": the screen tests start `uv run fridayd demo`, and the job had no uv.
- system ran out of its 45 minutes at 54%: its tests ran one after another on a machine with four cores.
- What the checks run is what scripts/check.sh runs, so one can't pass while the other fails on the same code."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "checks.yml"


def jobs() -> dict[str, list[str]]:
    """Each job's steps in order: what it runs, or the action it uses."""
    found: dict[str, list[str]] = {}
    job = None
    in_jobs = False
    for line in WORKFLOW.read_text().splitlines():
        if re.match(r"^\S", line):
            in_jobs = line.startswith("jobs:")
        elif in_jobs and (name := re.match(r"^  ([a-z_-]+):\s*$", line)):
            job = found.setdefault(name[1], [])
        elif in_jobs and job is not None and (step := re.match(r"^      - (run|uses): (.+?)(\s+#.*)?$", line)):
            job.append(step[2].strip() if step[1] == "run" else f"uses {step[2].split('@')[0]}")
    return found


def limits() -> dict[str, int]:
    text = WORKFLOW.read_text()
    return {
        name: int(minutes)
        for name, minutes in re.findall(r"^  ([a-z_-]+):\n(?:    .*\n)*?    timeout-minutes: (\d+)", text, re.M)
    }


def test_the_workflow_reads_as_three_jobs_with_their_steps() -> None:
    found = jobs()
    assert set(found) == {"python", "system", "web"}
    assert all(any(s.startswith("uses actions/checkout") for s in steps) for steps in found.values())
    assert set(limits()) == set(found), "every job has a time limit"


def test_the_code_passes_the_lint_and_the_format_the_checks_ask_for() -> None:
    for args in (["check"], ["format", "--check"]):
        said = subprocess.run([sys.executable, "-m", "ruff", *args, "-q"], cwd=ROOT, capture_output=True, text=True)
        assert said.returncode == 0, (
            f"`ruff {' '.join(args)}` fails, as it would on GitHub:\n{said.stdout}{said.stderr}"
        )


def test_a_job_that_runs_uv_has_set_it_up_first() -> None:
    """The web tests count: src/test/server.ts and scripts/browser.mjs start `uv run fridayd demo`."""
    for started in ("web/src/test/server.ts", "web/scripts/browser.mjs"):
        assert 'spawn("uv"' in (ROOT / started).read_text(), f"{started} starts Friday with uv"
    for name, steps in jobs().items():
        needs = [i for i, s in enumerate(steps) if s.startswith(("uv ", "pnpm --dir web test"))]
        if not needs:
            continue
        assert "uses astral-sh/setup-uv" in steps, f"{name} runs {steps[needs[0]]!r} with no uv on the machine"
        assert steps.index("uses astral-sh/setup-uv") < needs[0], f"{name} sets uv up after it needs it"
        assert "uv sync --frozen" in steps, f"{name} has no Python to run Friday with"
        later = [i for i in needs if steps[i] != "uv sync --frozen"]
        assert steps.index("uv sync --frozen") < later[0], f"{name} installs Friday after it needs it"


def test_the_python_tests_are_split_over_the_machines_four_cores() -> None:
    runs = [s for steps in jobs().values() for s in steps if re.match(r"uv run pytest\b", s)]
    assert len(runs) == 2, "the system tests and the rest, each in its own job"
    for run in runs:
        assert re.search(r"(^| )-n 4( |$)", run), f"{run!r}: one after another, the tests outlast the job's time limit"


def test_between_them_the_two_pytest_jobs_run_every_python_test() -> None:
    found = jobs()
    assert "uv run pytest --ignore=tests/system -n 4" in found["python"]
    assert "uv run pytest tests/system -n 4" in found["system"]


def test_the_checks_run_what_check_sh_runs() -> None:
    """All but the Mac and iPhone apps' tests, which need a Mac. check.sh names pnpm through npx and runs pytest
    whole."""
    script = [line.split("  #")[0].strip() for line in (ROOT / "scripts" / "check.sh").read_text().splitlines()]
    script = [re.sub(r"^npx --yes pnpm@[\d.]+ ", "pnpm ", line) for line in script if re.match(r"(uv|npx) ", line)]
    assert len(script) == 6, f"check.sh runs six checks before the apps' own: {script}"
    on_github = [s for steps in jobs().values() for s in steps]
    for line in script:
        if line == "uv run pytest":
            continue  # in two jobs there: test_between_them_the_two_pytest_jobs_run_every_python_test
        if line == "pnpm --dir web test":
            continue  # in parts there: test_the_web_tests_run_in_parts_that_together_are_all_of_them
        assert line in on_github, f"check.sh runs {line!r}; GitHub's checks don't"


def test_the_web_tests_run_in_parts_that_together_are_all_of_them() -> None:
    """25 Dec: GitHub stopped the web job at its 40 minutes with 51 of the 72 screen files done, so nothing said whether
    the rest passed. Now they run in parts at the same time, each on a machine of its own, every part to its end."""
    web = WORKFLOW.read_text().split("\n  web:\n")[1]
    parts = [int(n) for n in re.search(r"\n        part: \[([\d, ]+)\]\n", web)[1].split(",")]
    of = re.findall(r"- run: pnpm --dir web test --shard=\$\{\{ matrix\.part \}\}/(\d+)\n", web + "\n")
    assert of == [str(len(parts))] and parts == list(range(1, len(parts) + 1)), "every part, none twice"
    assert len(parts) >= 3
    assert "      fail-fast: false" in web, "one part failing doesn't stop the others from saying what they found"


def test_the_checks_use_the_uv_friday_is_built_with() -> None:
    """25 Dec: with no version named, GitHub's machines took the newest uv, and with it a newer Python and SQLite than
    Friday ships with: main failed there on code that passed here. The version changes here, on purpose."""
    text = WORKFLOW.read_text()
    named = re.findall(r"uses: astral-sh/setup-uv@\S+[^\n]*\n        with:\n          version: \"([\d.]+)\"", text)
    assert len(named) == text.count("uses: astral-sh/setup-uv@") == 3 and len(set(named)) == 1, named


def test_the_web_tests_give_each_worker_two_cores() -> None:
    """6 Dec, on four of debian's cores: four screen workers, each with a Friday planning on threads of its own, ran six
    screen tests past their 30 s limit; alone they passed. Both projects, so `pnpm coverage` measures them together."""
    config = (ROOT / "web" / "vite.config.ts").read_text()
    assert re.search(
        r"const WORKERS = Math\.min\(4, Math\.max\(1, Math\.floor\(os\.availableParallelism\(\) / 2\)\)\)", config
    )
    assert config.count("maxWorkers: WORKERS") == 2 and "maxWorkers: 4" not in config


def test_each_job_has_time_for_what_it_took_on_four_cores() -> None:
    """Measured on GitHub's (25 Dec): python 32 min, system 29 min, and web, in one part, stopped at its 40."""
    assert limits() == {"python": 45, "system": 45, "web": 40}


def test_the_checks_run_on_what_is_pushed_to_main_too() -> None:
    """23 Dec: they ran on pull requests only, and Friday's own changes are pushed to main, so nothing checked them on
    GitHub. A later push doesn't stop the check of an earlier one there: each says whether that change was good."""
    text = WORKFLOW.read_text()
    begins = text[text.index("\non:") : text.index("\npermissions:")]
    assert re.search(r"^  push:\n    branches: \[main\]$", begins, re.M), begins
    assert re.search(r"^  pull_request:$", begins, re.M), begins
    assert "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in text
    # 24 Dec, the second audit: main's pushes shared one group, and GitHub drops the one waiting in a group when
    # another comes: each push is a group of its own, each pull request one
    assert "group: checks-${{ github.event.pull_request.number || github.sha }}" in text
