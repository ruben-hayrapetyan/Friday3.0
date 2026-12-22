"""tests/linux/all.sh (22 Dec): the one line that builds Friday for Linux and tries it every way before a release, its
steps side by side. Run here on a throwaway tree with stand-ins for each step, for what it must never do: say it
passed when a part of it didn't (22 Dec: one line running them side by side ended 0 with the update test failed)."""

import os
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
BUILDS = ("Linux/build.sh", "Linux/packages.sh")
TRIES = ("fresh-systems", "systemd", "window", "packages", "calendars")
NAME = "Friday-9.9.9.1-linux-x86_64.tar.gz"


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    (tmp_path / "tests" / "linux").mkdir(parents=True)
    (tmp_path / "Linux").mkdir()
    everything = tmp_path / "tests" / "linux" / "all.sh"
    everything.write_text((REPO / "tests" / "linux" / "all.sh").read_text())
    makes = {
        "Linux/build.sh": f'mkdir -p "$ROOT/Linux/build" && echo tar > "$ROOT/Linux/build/{NAME}"',
        "Linux/packages.sh": 'touch "$ROOT"/Linux/build/{friday_9.9.9.1_amd64.deb,friday-9.9.9.1.x86_64.rpm}',
    }
    for script in (*BUILDS, *(f"tests/linux/{t}.sh" for t in TRIES)):
        (tmp_path / script).write_text(
            '#!/bin/bash\nROOT="$(cd "$(dirname "$0")" && while [ ! -d tests ]; do cd ..; done && pwd)"\n'
            f'echo "{script} $(basename "${{1:-}}")" >> "$ROOT/ran.txt"\n{makes.get(script, ":")}\n'
            f'if [ -e "$ROOT/fails-{Path(script).stem}-{Path(script).parts[0]}" ]; then\n'
            f'  echo "FAIL of {script}"; exit 1\nfi\n'
            f'echo "OK {script}"\n'
        )
        (tmp_path / script).chmod(0o755)
    return tmp_path


def real_disk(tree: Path) -> Path:
    return tree.with_name(f"{tree.name}-disk")


def run(tree: Path, *args: str, disk: str = "ext2/ext3") -> subprocess.CompletedProcess[str]:
    """`disk`: what the tree is on, as `stat -f -c %T` says it: "tmpfs" is memory, as debian's /tmp."""
    bin_ = tree / "stand-ins"
    bin_.mkdir(exist_ok=True)
    (bin_ / "stat").write_text(f"#!/bin/sh\necho {disk}\n")
    (bin_ / "stat").chmod(0o755)
    real_disk(tree).mkdir(exist_ok=True)
    env = {"PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(tree), "FRIDAY_REAL_DISK": str(real_disk(tree))}
    return subprocess.run(["bash", str(tree / "tests" / "linux" / "all.sh"), *args], capture_output=True, text=True,
                          timeout=60, env=env)  # fmt: skip


def test_builds_then_tries_every_way(tree: Path) -> None:
    done = run(tree)
    assert done.returncode == 0, done.stdout + done.stderr
    ran = [line.split()[0] for line in (tree / "ran.txt").read_text().splitlines()]
    assert ran[0] == "Linux/build.sh"
    assert sorted(ran[1:]) == sorted(["Linux/packages.sh", *(f"tests/linux/{t}.sh" for t in TRIES)])
    # its window is timed: over before five systems unpack beside it (22 Dec: it hadn't opened in 12 s)
    assert max(ran.index("tests/linux/window.sh"), ran.index("Linux/packages.sh")) < min(
        ran.index(f"tests/linux/{t}.sh") for t in TRIES if t != "window"
    )
    assert done.stdout.strip().endswith("Friday for Linux passed everything.")
    results = tree / "tests" / "linux" / "results"
    assert all((results / f"all-{t}.txt").exists() for t in TRIES)


@pytest.mark.parametrize("bad", TRIES)
def test_any_part_failing_fails_it_and_is_named_last(tree: Path, bad: str) -> None:
    (tree / f"fails-{bad}-tests").write_text("")
    done = run(tree)
    assert done.returncode == 1, done.stdout
    assert f"FAIL of tests/linux/{bad}.sh" in done.stdout, done.stdout
    assert done.stdout.strip().splitlines()[-1] == f"Friday for Linux failed: {bad}"
    assert len((tree / "ran.txt").read_text().splitlines()) == 2 + len(TRIES)  # the others are still tried, and said


@pytest.mark.parametrize("bad", ["build", "packages"])
def test_a_build_that_fails_stops_there(tree: Path, bad: str) -> None:
    (tree / f"fails-{bad}-Linux").write_text("")
    done = run(tree)
    assert done.returncode == 1 and f"FAIL of Linux/{bad}.sh" in done.stdout
    assert done.stdout.strip().splitlines()[-1] == f"Friday for Linux failed: Linux/{bad}.sh"
    assert not re.search("tests/linux/(fresh|systemd|packages)", (tree / "ran.txt").read_text())


def test_the_packages_are_kept_only_when_asked(tree: Path) -> None:
    """Test users have the install line: 700 MB of packages needn't come back to the Mac for them."""
    assert run(tree).returncode == 0
    assert sorted(p.name for p in (tree / "Linux" / "build").iterdir()) == [NAME]
    assert run(tree, "--keep-packages").returncode == 0
    assert len(list((tree / "Linux" / "build").iterdir())) == 3


# ---- 22 Dec: debian's /tmp, where remote-run puts the project, is 12 GB of memory shared with everything else there.
# It filled in the middle of a run, the results were cut short, and it read as two parts of Friday failing.


@pytest.mark.parametrize("bad", [None, "systemd"])
def test_a_project_kept_in_memory_is_built_and_tried_on_the_real_disk(tree: Path, bad: str | None) -> None:
    if bad:
        (tree / f"fails-{bad}-tests").write_text("")
    done = run(tree, "--keep-packages", disk="tmpfs")
    assert not (tree / "ran.txt").exists(), "nothing was built where it was put"
    last = f"Friday for Linux failed: {bad}" if bad else "Friday for Linux passed everything."
    assert (done.returncode, done.stdout.strip().splitlines()[-1]) == (1 if bad else 0, last), done.stderr
    assert all((tree / "tests" / "linux" / "results" / f"all-{t}.txt").exists() for t in TRIES), "its words come back"
    built = sorted(p.name for p in (tree / "Linux" / "build").glob("*"))
    assert built == ([] if bad else sorted([NAME, "friday_9.9.9.1_amd64.deb", "friday-9.9.9.1.x86_64.rpm"]))
    assert not list(real_disk(tree).iterdir()), "the copy is taken away"


@pytest.mark.parametrize("disk", ["tmpfs", "ext2/ext3"])
def test_a_full_disk_is_said_as_one_not_as_friday_failing(tree: Path, disk: str) -> None:
    """A part whose result couldn't be written; and results that can't be brought back."""
    script = tree / "tests" / "linux" / "calendars.sh"
    script.write_text('#!/bin/bash\nHERE="$(cd "$(dirname "$0")" && pwd)"\nmkdir "$HERE/results/all-calendars.exit"\n')
    done = run(tree, disk=disk)
    assert done.returncode == 1
    assert "calendars: its result couldn't be written" in done.stdout
    assert done.stdout.strip().splitlines()[-1] == "Friday for Linux failed: calendars"


def test_results_that_cant_be_brought_back_fail_it(tree: Path) -> None:
    (tree / "Linux" / "build").write_text("in the way")
    done = run(tree, "--keep-packages", disk="tmpfs")
    assert done.returncode == 1
    assert (
        done.stdout.strip()
        .splitlines()[-1]
        .startswith("Friday for Linux failed: what it built couldn't be brought back")
    )
