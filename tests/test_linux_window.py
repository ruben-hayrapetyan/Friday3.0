"""Friday for Linux's window (22 Dec): its rules (Linux/window/*.js: links, notifications, the timer, the keys, what
stays in the window) by their own Node tests, run here so every check runs them; and what goes in the app. The real
window is tests/linux/window.sh's, on debian."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

LINUX = Path(__file__).resolve().parents[1] / "Linux"
WINDOW = LINUX / "window"


@pytest.mark.skipif(shutil.which("node") is None, reason="no Node here")
def test_the_windows_rules() -> None:
    tests = sorted(str(t) for t in (WINDOW / "tests").glob("*.test.js"))
    assert tests
    # each file given a minute and a half: one that hangs is named, with the rest's
    run = ["node", "--test", "--test-reporter=tap", "--test-timeout=90000", *tests]
    said = subprocess.run(run, capture_output=True, text=True, timeout=300, cwd=WINDOW)
    broken = [part[:900] for part in re.split(r"(?m)^(?=\s*(?:not )?ok \d)", said.stdout) if "not ok" in part[:40]]
    assert said.returncode == 0, "\n".join(broken) or (said.stdout + said.stderr)[-4000:]


def test_everything_the_window_loads_goes_in_the_app() -> None:
    """window.sh copies *.js, *.cjs, *.html, package.json and the icon: another kind of file would be missing."""
    script = (LINUX / "window.sh").read_text()
    assert 'Linux/window/*.js "$REPO"/Linux/window/*.cjs "$REPO"/Linux/window/*.html' in script
    assert 'site/images/icon.png" "$APP/friday.png"' in script
    here = {p.name for p in WINDOW.iterdir() if p.is_file()}
    loaded = {json.loads((WINDOW / "package.json").read_text())["main"]}
    for file in [*WINDOW.glob("*.js"), *WINDOW.glob("*.html")]:
        text = file.read_text()
        loaded |= set(re.findall(r'from "\./([^"]+)"', text)) | set(re.findall(r'(?:src|href)="([^":]+)"', text))
        loaded |= set(re.findall(r'join\(HERE, "([^"]+)"\)', text))
    assert loaded - {"friday.png"} <= here, loaded - here
    assert all(name.endswith((".js", ".cjs", ".html", "package.json")) for name in here), here


def test_the_page_reaches_nothing_of_the_computers() -> None:
    main = (WINDOW / "main.js").read_text()
    assert "contextIsolation: true, sandbox: true, nodeIntegration: false" in main
    preload = (WINDOW / "preload.cjs").read_text()
    assert re.findall(r'require\("([^"]+)"\)', preload) == ["electron"]


def test_electrons_download_is_pinned_and_checked() -> None:
    script = (LINUX / "window.sh").read_text()
    assert re.search(r"^ELECTRON=\d+\.\d+\.\d+$", script, re.M) and re.search(r"^SHA256=[0-9a-f]{64}$", script, re.M)
    assert "sha256sum -c" in script and script.count("right ||") == 1 and "if ! right" in script


def test_every_script_friday_runs_goes_in_the_download() -> None:
    """22 Dec: the desktop's calendars had their reader, tested, and the build left it out of the download."""
    build = (LINUX / "build.sh").read_text()
    left_out = {"build.sh", "bundle.sh", "packages.sh", "window.sh"}  # what makes the download
    scripts = {p.name for p in LINUX.iterdir() if p.is_file() and p.suffix in (".sh", ".py")} | {"friday-open"}
    assert {"ask.py", "calendars.py", "setup.sh"} <= scripts
    packed = set(
        re.findall(r"[\w-]+\.py|[\w-]+\.sh|friday-open", build.split("Adding the scripts")[1].split("VERSION")[0])
    )
    assert scripts - left_out == packed
