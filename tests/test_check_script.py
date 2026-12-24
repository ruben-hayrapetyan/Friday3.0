"""What scripts/check.sh and the screen tests rely on, held so it doesn't slip back (13 Nov: "for any bugs that you
fixed, there should be tests that should have caught those bugs").

- check.sh shows pytest's pass and fail counts: pytest is already quiet (pyproject's addopts -q), and check.sh's own -q
  hid them, so a passing run couldn't be read off its summary.
- The web tests' Friday has a made-up key for every app key Friday reads (integrations/keys.py): without one, a
  service's box read "not ready" on any checkout without the gitignored Mac/app_keys.json (a contributor's fork,
  GitHub's checks), and its tests failed there only. The keys are in web/scripts/sample-env.mjs since 6 Dec, which
  the screen tests and the browser checks both start their Friday with.
- check.sh runs the iPhone app's own tests beside the Mac app's (24 Dec, the second audit: nothing ran them but by
  hand, though TESTING.md counts them)."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_check_sh_runs_pytest_without_quieting_it_twice() -> None:
    addopts = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["pytest"]["ini_options"]["addopts"]
    runs = [line.split("#")[0] for line in (ROOT / "scripts" / "check.sh").read_text().splitlines()]
    pytest_runs = [line for line in runs if re.match(r"\s*uv run pytest\b", line)]
    assert pytest_runs, "check.sh runs the Python tests"
    if "-q" in addopts.split():
        for line in pytest_runs:
            assert "-q" not in line.split(), f"{line.strip()!r}: pytest is already -q; another hides its counts"


def test_the_screen_tests_stand_in_every_app_key() -> None:
    read = set()
    for source in (ROOT / "src" / "friday" / "integrations").glob("*.py"):
        read |= set(re.findall(r'keys\.get\("([a-z_]+)"\)', source.read_text()))
    assert read, "Friday reads its app keys by name"
    sample = (ROOT / "web" / "scripts" / "sample-env.mjs").read_text()
    missing = sorted(name for name in read if f"{name.upper()}:" not in sample)
    assert not missing, f"web/scripts/sample-env.mjs has no made-up key for {missing}"
    assert "`FRIDAY_${k}`" in sample, "each made-up key is given to Friday as FRIDAY_<NAME>"
    for started in ("web/src/test/server.ts", "web/scripts/browser.mjs"):
        assert "sampleEnv()" in (ROOT / started).read_text(), f"{started} starts its Friday with sampleEnv()"


def test_check_sh_runs_both_apps_own_tests_where_there_is_a_swift_compiler() -> None:
    text = (ROOT / "scripts" / "check.sh").read_text()
    [line] = [line for line in text.splitlines() if "xcrun" in line]
    assert "command -v xcrun" in line and line.index("Mac/test.sh") < line.index("iPhone/test.sh")
    for script in ("Mac/test.sh", "iPhone/test.sh"):
        assert (ROOT / script).stat().st_mode & 0o111, f"{script} runs by its name"
    for said in ("README.md", ".github/pull_request_template.md"):  # what each says check.sh runs
        [line] = [
            line for line in (ROOT / said).read_text().splitlines() if "scripts/check.sh" in line and "ruff" in line
        ]
        assert "iPhone" in line, f"{said}: {line}"
