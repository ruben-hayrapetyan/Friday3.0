"""tests/linux/all.sh (22 Dec): the one line that builds Friday for Linux and tries it every way before a release, its
steps side by side. Run here on a throwaway tree with stand-ins for each step, for what it must never do: say it
passed when a part of it didn't (22 Dec: one line running them side by side ended 0 with the update test failed)."""

import contextlib
import os
import re
import signal
import subprocess
import time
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


def stand_in(tree: Path, name: str, does: str) -> None:
    """A program of the computer's own, in its place on the tree's PATH."""
    (tree / "stand-ins").mkdir(exist_ok=True)
    (tree / "stand-ins" / name).write_text(f"#!/bin/sh\n{does}\n")
    (tree / "stand-ins" / name).chmod(0o755)


# podman as the clean-up sees it: each container and image is a file holding what it was made with
PODMAN = """ROOT=ROOT_HERE
case "$1 $*" in
  "run "*) shift; echo "$*" > "$ROOT/podman/container-$$" ;;
  "ps "*) echo "$*" >> "$ROOT/asked.txt"
    for f in "$ROOT"/podman/container-*; do [ -e "$f" ] || continue
      all="$*"; want="${all##*label=}"
      case "$want" in friday-linux-run=*) grep -q -- "$want" "$f" && basename "$f" ;; esac
    done ;;
  "rm "*) shift 2; for c; do echo "$c" >> "$ROOT/removed.txt"; unlink "$ROOT/podman/$c"; done ;;
esac
exit 0"""


def started(tree: Path, *args: str, disk: str = "ext2/ext3") -> subprocess.Popen[str]:
    """`disk`: what the tree is on, as `stat -f -c %T` says it: "tmpfs" is memory, as debian's /tmp. In a process
    group of its own, as remote-run starts it."""
    stand_in(tree, "stat", f"echo {disk}")
    (tree / "podman").mkdir(exist_ok=True)
    stand_in(tree, "podman", PODMAN.replace("ROOT_HERE", str(tree)))
    real_disk(tree).mkdir(exist_ok=True)
    env = {
        "PATH": f"{tree / 'stand-ins'}:{os.environ['PATH']}",
        "HOME": str(tree),
        "FRIDAY_REAL_DISK": str(real_disk(tree)),
    }
    return subprocess.Popen(["bash", str(tree / "tests" / "linux" / "all.sh"), *args], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, env=env, start_new_session=True)  # fmt: skip


def run(tree: Path, *args: str, disk: str = "ext2/ext3") -> subprocess.CompletedProcess[str]:
    ran = started(tree, *args, disk=disk)
    out, err = ran.communicate(timeout=60)
    return subprocess.CompletedProcess(ran.args, ran.returncode, out, err)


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


# ---- 23 Dec, the second audit: a release that stops partway has remote-run TERM the run and KILL it a second later.
# The copy of the project, the app's keys in it, was only half removed, and the containers it had started went on.


def until(done, seconds: float = 20) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if done():
            return True
        time.sleep(0.05)
    return bool(done())


@pytest.mark.parametrize("disk", ["tmpfs", "ext2/ext3"])
def test_a_run_cut_short_leaves_nothing_behind(tree: Path, disk: str) -> None:
    stand_in(tree, "rm", 'sleep 1.3\nexec /bin/rm "$@"')  # a whole project takes a while to remove
    for keys in ("app_keys.json", "google_client.json"):
        (tree / "Linux" / keys).write_text("{}")
    (tree / "podman").mkdir()
    (tree / "podman" / "container-of-another").write_text("-d --label friday-linux-run=1-2 ubuntu")
    (tree / "tests" / "linux" / "systemd.sh").write_text(
        f'podman run -d --label "friday-linux-run=$FRIDAY_LINUX_RUN" ubuntu\ntouch {tree}/up\nsleep 60\n'
    )
    run_ = started(tree, disk=disk)
    try:
        assert until((tree / "up").exists), "it got as far as the containers"
        assert len(list((tree / "podman").iterdir())) == 2
        os.killpg(run_.pid, signal.SIGTERM)
        time.sleep(1)
    finally:
        with contextlib.suppress(ProcessLookupError, PermissionError):  # all of it may have ended by now
            os.killpg(run_.pid, signal.SIGKILL)
    run_.communicate(timeout=20)
    assert until(lambda: not list(real_disk(tree).iterdir())), "the copy, its keys with it"
    assert until(lambda: [p.name for p in (tree / "podman").iterdir()] == ["container-of-another"]), "its containers"
    assert (tree / "Linux" / "app_keys.json").exists(), "only what the run made is its to take away"


def test_the_keys_go_first(tree: Path) -> None:
    """Whatever stops the clean-up, the keys aren't what's left."""
    stand_in(tree, "rm", f'echo "$*" >> {tree}/rm.txt\nexec /bin/rm "$@"')
    (tree / "Linux" / "app_keys.json").write_text("{}")
    assert run(tree, disk="tmpfs").returncode == 0
    said = [line for line in (tree / "rm.txt").read_text().splitlines() if str(real_disk(tree)) in line]
    first = next(i for i, line in enumerate(said) if "app_keys.json" in line and "google_client.json" in line)
    whole = next(i for i, line in enumerate(said) if "/" not in line.partition("/friday-linux-all.")[2])
    assert first < whole


def test_what_a_run_killed_outright_left_goes_a_day_later(tree: Path) -> None:
    now = int(time.time())
    real_disk(tree).mkdir()
    for name in (f"friday-linux-all.{now - 90_000}-7.abc", f"friday-linux-all.{now - 600}-8.def", "friday-vm"):
        (real_disk(tree) / name).mkdir()
    assert run(tree, disk="tmpfs").returncode == 0
    left = {p.name for p in real_disk(tree).iterdir()}
    assert left == {f"friday-linux-all.{now - 600}-8.def", "friday-vm"}, "one still running, and what isn't its"
    first = (tree / "asked.txt").read_text().splitlines()[0]
    assert "label=friday-linux-run" in first and "until=24h" in first


def test_every_container_says_which_run_its_of() -> None:
    """A container is outside the run's processes: only its label finds it."""
    starts = 0
    for script in sorted((REPO / "tests" / "linux").glob("*.sh")):
        for line in re.findall(r"^\s*podman (?:run|create)\b.*$", script.read_text(), re.MULTILINE):
            starts += 1
            assert '--label "friday-linux-run=${FRIDAY_LINUX_RUN:-alone}"' in line, (script.name, line)
    assert starts >= 4


def test_every_image_a_run_makes_is_named_after_it() -> None:
    made = [
        (script.name, name)
        for script in sorted((REPO / "tests" / "linux").glob("*.sh"))
        for name in re.findall(r'"(localhost/[^"]+)"', script.read_text())
        if script.name != "all.sh"
    ]
    assert len(made) >= 3
    for script, name in made:
        assert re.fullmatch(r"localhost/friday-test-[^:]+:\$\{FRIDAY_LINUX_RUN:-\$\$\}", name), (script, name)
