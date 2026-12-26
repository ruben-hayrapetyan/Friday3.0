"""iPhone/pages.sh --check, which Xcode asks before every build (26 Dec): an iPhone build never carries pages older than
web/ is. On a folder of its own."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for file in ("iPhone/pages.sh", "web/phone.html", "web/vite.config.ts", "web/package.json"):
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / file, tmp_path / file)
    (tmp_path / "web/src/app").mkdir(parents=True)
    for file in ("web/src/main.tsx", "web/src/app/wire.ts", "web/src/app/wire.test.ts"):
        (tmp_path / file).write_text("")
    return tmp_path


def at(file: Path, minute: int) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.touch()
    os.utime(file, (1_800_000_000 + 60 * minute,) * 2)


def check(repo: Path) -> tuple[int, str]:
    run = subprocess.run(["bash", str(repo / "iPhone/pages.sh"), "--check"], capture_output=True, text=True)
    return run.returncode, run.stdout


def built(repo: Path) -> None:
    for file in (repo / "web").rglob("*.*"):
        if file.is_file():
            at(file, 0)
    at(repo / "iPhone/Generated/Pages/phone.html", 1)


def test_none_built_stops_the_build(repo: Path) -> None:
    code, said = check(repo)
    assert code == 1 and said.startswith("error: ") and "run iPhone/pages.sh" in said  # Xcode shows "error:" lines


def test_built_since_the_last_change_is_fine(repo: Path) -> None:
    built(repo)
    assert check(repo) == (0, "")


OF_THE_PAGES = ["src/main.tsx", "src/app/wire.ts", "src/app/new.tsx", "phone.html", "vite.config.ts", "package.json"]


@pytest.mark.parametrize("changed", OF_THE_PAGES)
def test_a_change_to_the_pages_since_stops_it_and_says_which(repo: Path, changed: str) -> None:
    built(repo)
    at(repo / "web" / changed, 2)
    code, said = check(repo)
    assert code == 1 and said.startswith("error: ") and changed in said


def test_a_change_to_a_test_does_not(repo: Path) -> None:
    built(repo)
    at(repo / "web/src/app/wire.test.ts", 2)
    at(repo / "web/src/app/Pages.screen.test.tsx", 2)
    assert check(repo) == (0, "")
