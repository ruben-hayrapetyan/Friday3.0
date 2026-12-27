"""The scripts beside Friday (scripts/), each run as it is from a throwaway copy, with stand-ins for whatever it would
start, build, sign or send: nothing here reaches your Friday, the hub or the site (23 Dec, the audit: most had no test,
and one had not run since versions got their fourth number)."""

import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from friday.sync.updates import newer
from tests.integrations.fake_asana import HARNESS as ASANA
from tests.integrations.fake_asana import FakeAsana
from tests.integrations.kit import serve
from tests.system.test_prepare_release import git, prepare, setup  # noqa: F401  (setup: the fixture)

REPO = Path(__file__).resolve().parents[1]


def scratch(tmp_path: Path, script: str) -> Path:
    """A throwaway repo that holds this one script."""
    (tmp_path / "repo" / "scripts").mkdir(parents=True)
    shutil.copy2(REPO / "scripts" / script, tmp_path / "repo" / "scripts")
    return tmp_path / "repo"


def stand_in(tmp_path: Path, name: str, does: str = "") -> None:
    """A command of that name which writes down how it was called, then does `does`."""
    (tmp_path / "bin").mkdir(exist_ok=True)
    tool = tmp_path / "bin" / name
    tool.write_text(f'#!/bin/bash\necho "{name} $*" >> "{tmp_path}/calls.txt"\n{does}\n')
    tool.chmod(0o755)


def calls(tmp_path: Path) -> list[str]:
    found = tmp_path / "calls.txt"
    return found.read_text().splitlines() if found.exists() else []


def run(tmp_path: Path, script: str, *args: str, **env: str) -> subprocess.CompletedProcess:
    path = f"{tmp_path}/bin:{Path(sys.executable).parent}:/usr/bin:/bin:/usr/sbin:/sbin"
    return subprocess.run(["bash", str(tmp_path / "repo" / "scripts" / script), *args], capture_output=True, text=True,
                          timeout=120, env={"PATH": path, "HOME": str(tmp_path / "home")} | env)  # fmt: skip


# deploy.sh


@pytest.mark.parametrize(("args", "app"), [(["--no-restart"], "built"), ([], "installed")])
def test_deploy_says_why_the_friday_command_wasnt_installed(tmp_path: Path, args: list[str], app: str) -> None:
    """23 Dec, the audit: its last words were "Installing the friday command…" whatever went wrong there."""
    repo = scratch(tmp_path, "deploy.sh")
    (repo / "Mac").mkdir()
    (repo / "Mac" / "build.sh").write_text(f'#!/bin/bash\necho "build $*" >> "{tmp_path}/calls.txt"\n')
    (repo / "Mac" / "build.sh").chmod(0o755)
    stand_in(tmp_path, "uv", 'echo "error: No space left on device" >&2; exit 2')
    for never in ("curl", "ditto"):
        stand_in(tmp_path, never)
    done = run(tmp_path, "deploy.sh", *args)
    assert done.returncode != 0
    assert "error: No space left on device" in done.stderr
    assert f"The app is {app}, but the friday command isn't" in done.stderr
    assert not any(c.startswith(("curl", "ditto")) for c in calls(tmp_path))


# fresh_user.sh


def test_a_fresh_user_that_couldnt_be_set_up_says_where_to_look(tmp_path: Path) -> None:
    """23 Dec, the audit: when `fridayd init` failed the script ended without a word."""
    scratch(tmp_path, "fresh_user.sh")
    stand_in(tmp_path, "uv", 'echo "init broke"; exit 2')
    stand_in(tmp_path, "npx")
    done = run(tmp_path, "fresh_user.sh", FRIDAY_FRESH_ROOT=str(tmp_path / "fresh"))
    assert done.returncode == 1 and "Setting it up failed; see " in done.stderr
    log = Path(done.stderr.split("see ")[1].strip())
    assert log.read_text() == "init broke\n"
    assert len([c for c in calls(tmp_path) if c.startswith(("uv", "npx"))]) == 1, "nothing was started after it"


@pytest.fixture
def sleeper() -> Iterator:
    """Programs that only wait, started with the command line given; stopped afterwards by their own ids."""
    started: list[subprocess.Popen] = []

    def start(*words: str) -> subprocess.Popen:
        program = "import time; print('up', flush=True); time.sleep(60)"
        one = subprocess.Popen([sys.executable, "-c", program, *words], stdout=subprocess.PIPE)
        started.append(one)
        assert one.stdout is not None and one.stdout.readline() == b"up\n"
        return one

    yield start
    for one in started:
        one.kill()
        one.wait()


def test_stopping_a_fresh_user_stops_only_its_own_programs(tmp_path: Path, sleeper) -> None:  # noqa: ANN001
    """23 Dec, the audit: a fresh user's ports are kept after a restart of the Mac, and whatever had taken one since was
    stopped in its place, on `stop` and on every new start."""
    scratch(tmp_path, "fresh_user.sh")
    root = tmp_path / "fresh"
    folder = root / "2026-10-28-120000"
    (folder / "data").mkdir(parents=True)
    (folder / "ports").write_text("18790\n15190\n15191\n")
    (root / "current").symlink_to(folder)
    server = sleeper("fridayd", "--data-dir", str(folder / "data"), "serve", "--port", "18790")
    website = sleeper("node", "vite", "--port", "15190", "--strictPort")
    other = sleeper("-m", "phone.standin", "--port", "18790")
    elsewhere = sleeper("node", "vite", "--port", "5173")  # another project's website, on a port this user had
    on = {"18790": [server, other], "15190": [website], "15191": [elsewhere]}
    lines = [
        f"*tcp:{port}*) echo '{' '.join(str(p.pid) for p in found)}' | tr ' ' '\\n' ;;" for port, found in on.items()
    ]
    stand_in(tmp_path, "lsof", 'case "$*" in ' + " ".join(lines) + " esac")
    done = run(tmp_path, "fresh_user.sh", "stop", FRIDAY_FRESH_ROOT=str(root))
    assert done.returncode == 0 and "Stopped. Its data stays in" in done.stdout, done.stdout + done.stderr
    assert not (root / "current").is_symlink()
    assert server.wait(10) != 0 and website.wait(10) != 0
    assert other.poll() is None and elsewhere.poll() is None


# practice-update.sh


def practice(tmp_path: Path, version: str) -> subprocess.CompletedProcess:
    repo = scratch(tmp_path, "practice-update.sh")
    (repo / "VERSION").write_text(f"{version}\n")
    app = repo / "Mac" / "build" / "Friday Test.app" / "Contents"
    (repo / "Mac").mkdir()
    (repo / "Mac" / "build.sh").write_text(
        f'#!/bin/bash\necho "build $* $FRIDAY_PRACTICE_FEED" >> "{tmp_path}/calls.txt"\nmkdir -p "{app}"\n'
    )
    (repo / "Mac" / "build.sh").chmod(0o755)
    stand_in(tmp_path, "ditto", 'cp -R "$1" "$2"')
    stand_in(tmp_path, "hdiutil", 'echo image > "${!#}"')
    for quiet in ("osascript", "plutil", "codesign", "pkill", "nohup", "curl", "open", "sleep"):
        stand_in(tmp_path, quiet)
    return run(tmp_path, "practice-update.sh")


@pytest.mark.parametrize(("version", "offers"), [("0.8.2.0", "0.8.3.0"), ("0.9.2.1", "0.9.3.0")])
def test_the_practice_update_is_offered_to_the_friday_it_was_made_beside(
    tmp_path: Path, version: str, offers: str
) -> None:
    """23 Dec, the audit: versions have four numbers since 16 Dec, and the script still took three: it built Friday
    Test for minutes, then stopped at "NEW: unbound variable". The copy it offers is everyone's (.0): the practice feed
    names no test user, and only they are offered a .1. It calls itself by the new number, or it would be offered
    again."""
    done = practice(tmp_path, version)
    assert done.returncode == 0, done.stdout + done.stderr
    feed = json.loads((tmp_path / "repo/Mac/build/practice-update/site/updates.json").read_text())
    assert [v["version"] for v in newer(feed, version)] == [offers] and newer(feed, offers) == []
    said = [c for c in calls(tmp_path) if c.startswith("plutil")]
    shown = offers.rsplit(".", 1)[0]
    for key, value in (("FridayVersion", offers), ("CFBundleShortVersionString", shown), ("CFBundleVersion", shown)):
        assert any(f"-replace {key} -string {value} " in c for c in said), (key, said)


def test_a_version_the_practice_update_cant_read_stops_it_before_anything_is_quit_or_built(tmp_path: Path) -> None:
    done = practice(tmp_path, "0.9.2")
    assert done.returncode != 0 and "0.9.2" in done.stderr
    assert calls(tmp_path) == []


# mutation.sh


def mutation(tmp_path: Path, results: str, exits: int = 0) -> subprocess.CompletedProcess:
    repo = scratch(tmp_path, "mutation.sh")
    (repo / "src" / "friday").mkdir(parents=True)
    (tmp_path / "results.txt").write_text(results)
    # mutmut lists only what isn't killed, unless asked for all of it
    stand_in(tmp_path, "uv", f"""case "$*" in
  *"mutmut run"*) echo "Failed to run clean test"; exit {exits} ;;
  *"--all"*) cat "{tmp_path}/results.txt" ;;
  *) grep -v ': killed$' "{tmp_path}/results.txt" || true ;;
esac""")  # fmt: skip
    return run(tmp_path, "mutation.sh", "src/friday")


@pytest.mark.parametrize(("results", "exits"), [
    ("friday.a.x__mutmut_1: not checked\nfriday.a.x__mutmut_2: not checked\n", 1),
    ("friday.a.x__mutmut_1: killed\nfriday.a.x__mutmut_2: not checked\n", 0),
    ("", 1), ("", 0),
])  # fmt: skip
def test_a_mutation_run_that_didnt_happen_gives_no_score(tmp_path: Path, results: str, exits: int) -> None:
    """23 Dec, the audit: a run mutmut stopped before trying one change was scored "0 of N changes survived", which
    reads as a perfect one. Its own words say why it stopped."""
    done = mutation(tmp_path, results, exits)
    assert done.returncode != 0
    assert "survived" not in done.stdout and not (tmp_path / "repo/.mutants/score.txt").exists()
    assert "Failed to run clean test" in done.stdout and "No score" in done.stderr
    assert not (tmp_path / "repo/setup.cfg").exists()


def test_every_change_no_test_killed_is_counted_and_listed(tmp_path: Path) -> None:
    left = ["survived", "no tests", "timeout", "suspicious", "segfault"]
    listed = "".join(f"friday.a.x__mutmut_{i}: {said}\n" for i, said in enumerate(["killed", *left]))
    done = mutation(tmp_path, listed)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "repo/.mutants/score.txt").read_text() == "src/friday: 5 of 6 changes survived\n"
    survivors = (tmp_path / "repo/.mutants/survivors.txt").read_text().splitlines()
    assert [s.split(": ")[1] for s in survivors] == left


def test_an_old_score_isnt_left_beside_a_run_that_stopped(tmp_path: Path) -> None:
    (tmp_path / "repo/.mutants").mkdir(parents=True)
    (tmp_path / "repo/.mutants/score.txt").write_text("src/friday: 0 of 9 changes survived\n")
    (tmp_path / "repo/scripts").mkdir()
    shutil.copy2(REPO / "scripts" / "mutation.sh", tmp_path / "repo/scripts")
    (tmp_path / "repo/src/friday").mkdir(parents=True)
    stand_in(tmp_path, "uv", "exit 1")
    assert run(tmp_path, "mutation.sh", "src/friday").returncode != 0
    assert not (tmp_path / "repo/.mutants/score.txt").exists()


# live-check.py


@pytest.mark.parametrize("due", ["2026-13-45T99:00:00Z", "next Friday at 5", "TBD"])
def test_a_due_friday_cant_read_fails_the_live_check_and_is_named(due: str) -> None:
    """23 Dec, the audit: it said "every due reads" whatever the service sent. Friday's sync passes a due it can't read
    on as it came, so nothing there ever failed for the check to notice."""
    fake = FakeAsana(ASANA.token)
    fake.add("Read the brief", "2026-10-22")
    fake.add("Send the slides", "2026-10-23T17:00")
    fake.add("Someday")
    bad = fake.add("Write the report", "2026-10-24T17:00")
    good = live_check(fake)
    assert good.returncode == 0 and "every due reads" in good.stdout, good.stdout + good.stderr
    fake.tasks[bad]["due_at"] = due
    said = live_check(fake)
    assert said.returncode == 1 and "every due reads" not in said.stdout, said.stdout + said.stderr
    assert bad in said.stdout and due in said.stdout
    assert ASANA.token not in said.stdout + said.stderr


def live_check(fake: FakeAsana) -> subprocess.CompletedProcess:
    address, stop = serve(fake)
    try:
        env = os.environ | {"FRIDAY_LIVE_TOKEN": ASANA.token, "FRIDAY_API_ASANA": f"{address}/api/1.0"}
        return subprocess.run([sys.executable, str(REPO / "scripts" / "live-check.py"), "asana"], env=env,
                              capture_output=True, text=True, timeout=120, cwd=REPO)  # fmt: skip
    finally:
        stop()


# prepare-release.sh, with stand-ins for the Mac's own tools too, so it's tried on every computer (the disk image, the
# signing and the notarizing are tried in tests/system/test_prepare_release.py, on a Mac)


DISK_IMAGES = """case $1 in
  create) while [ "$1" != -srcfolder ]; do shift; done; echo image > "${!#}"; cp -R "$2" "${!#}.holds" ;;
  attach) while [ "$1" != -mountpoint ]; do shift; done; cp -R "$3.holds/." "$2"
    printf 'Checksumming\\n/dev/disk9 \\tGUID_partition_scheme\\n/dev/disk10s1 \\t41504653 \\t%s\\n' "$2" ;;
  detach) here="$(dirname "$0")"; echo "$*" >> "$here/detached"
    [ "$(wc -l < "$here/detached")" -gt "$(cat "$here/busy" 2>/dev/null || echo 0)" ] ;;
esac"""


@pytest.fixture
def anywhere(setup: dict[str, Path]) -> dict[str, Path]:  # noqa: F811
    for name, does in (("ditto", 'cp -R "$1" "$2"'), ("hdiutil", DISK_IMAGES), ("stat", "echo 6"),
                       ("shasum", 'echo "abc123  $3"')):  # fmt: skip
        tool = setup["bin"] / name
        tool.write_text(f"#!/bin/bash\n{does}\n")
        tool.chmod(0o755)
    (setup["repo"] / "Mac" / "sign.sh").write_text("#!/bin/bash\n")
    git(setup["repo"], "commit", "-qam", "signing is a stand-in")
    git(setup["repo"], "branch", "-M", "main")
    return setup


def waiting(setup: dict[str, Path], version: str) -> dict:  # noqa: F811
    return json.loads((setup["laptop"] / "friday-releases/candidates" / version / "candidate.json").read_text())


def add(repo: Path, name: str, says: str) -> None:
    (repo / name).write_text(f"{says}\n")
    git(repo, "add", name)
    git(repo, "commit", "-qm", says)


@pytest.mark.parametrize(("busy", "starts"), [(0, True), (2, True), (0, False)])
def test_the_disk_image_it_tries_is_let_go_of_by_its_disk(anywhere: dict[str, Path], busy: int, starts: bool) -> None:
    """25 Dec: by its folder, a busy Mac could keep the disk, its image deleted: one more after each release."""
    (anywhere["bin"] / "busy").write_text(str(busy))
    if not starts:
        (anywhere["tmp"] / "wont-start").write_text("1")
    done = prepare(anywhere, "0.2.0.0")
    assert (done.returncode == 0) is starts, done.stderr
    assert (anywhere["bin"] / "detached").read_text().splitlines() == ["detach -quiet /dev/disk9"] * (busy + 1)


def test_a_file_never_committed_stops_a_release_and_is_named(anywhere: dict[str, Path]) -> None:
    """23 Dec, the audit: only changed files stopped it; a new one, forgotten in `git add`, went into the app while the
    commit written down for the version didn't have it."""
    repo = anywhere["repo"]
    (repo / "src").mkdir()
    (repo / "src" / "new_module.py").write_text("x = 1\n")
    done = prepare(anywhere, "0.2.0.0")
    assert done.returncode != 0 and "src/new_module.py" in done.stderr, done.stderr
    assert git(repo, "log", "-1", "--format=%s") == "signing is a stand-in"
    assert not (anywhere["laptop"] / "friday-releases").exists()


def test_what_git_ignores_and_notes_of_your_own_dont_stop_a_release(anywhere: dict[str, Path]) -> None:
    repo = anywhere["repo"]
    (repo / ".gitignore").write_text((REPO / ".gitignore").read_text())
    git(repo, "commit", "-qam", "what Friday's repo ignores")
    for made in ("web/node_modules/react/index.js", "web/src/node_modules/.vite/results.json", "notes of mine.txt"):
        (repo / made).parent.mkdir(parents=True, exist_ok=True)
        (repo / made).write_text("{}")
    done = prepare(anywhere, "0.2.0.0")
    assert done.returncode == 0, done.stderr
    assert waiting(anywhere, "0.2.0.0")["version"] == "0.2.0.0"


def test_notes_named_from_the_folder_youre_in_are_found_to_the_end(
    anywhere: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """23 Dec, the audit: they were found at the start, then looked for in the repo at the very end, after the build and
    Apple's check: a Python error, nothing sent, and the version already committed."""
    monkeypatch.chdir(anywhere["notes"].parent)
    done = prepare(anywhere, "0.2.0.0", notes=Path(anywhere["notes"].name))
    assert done.returncode == 0, done.stderr
    assert waiting(anywhere, "0.2.0.0")["notes"]["summary"] == "Friday updates itself."


# 23 Dec, the audit: test users' version was called the same as everyone's when it held a later fix from main, so the
# hub never asked to pass that fix on: it was held against main as it stands, not what everyone's was built from.
def test_a_fix_made_after_everyones_was_prepared_isnt_the_same(anywhere: dict[str, Path]) -> None:
    repo = anywhere["repo"]
    assert prepare(anywhere, "0.2.1.0").returncode == 0
    add(repo, "later.txt", "a fix after it")
    git(repo, "checkout", "-qb", "next")
    done = prepare(anywhere, "0.3.1.1", more=("--with", "0.2.1.0"))
    assert done.returncode == 0, done.stderr
    assert waiting(anywhere, "0.3.1.1")["with"] == "0.2.1.0" and "same_as_with" not in waiting(anywhere, "0.3.1.1")


@pytest.mark.parametrize("released", [False, True])
def test_everyones_prepared_and_nothing_since_is_the_same(anywhere: dict[str, Path], released: bool) -> None:
    """Still so once it's released: the record and the site it leaves on main aren't part of Friday itself."""
    repo = anywhere["repo"]
    assert prepare(anywhere, "0.2.1.0").returncode == 0
    if released:
        shutil.rmtree(anywhere["laptop"] / "friday-releases/candidates/0.2.1.0")
        record = {"versions": [{"version": "0.2.1.0", "commit": git(repo, "rev-parse", "HEAD")}]}
        for folder in ("releases", "site"):
            (repo / folder).mkdir()
        add(repo, "releases/released.json", json.dumps(record))
        add(repo, "site/index.html", "Friday 0.2.1")
    git(repo, "checkout", "-qb", "next")
    done = prepare(anywhere, "0.3.1.1", more=("--with", "0.2.1.0"))
    assert done.returncode == 0, done.stderr
    assert waiting(anywhere, "0.3.1.1")["same_as_with"] is True


def test_a_hub_that_cant_be_asked_stops_a_version_that_goes_with_everyones(anywhere: dict[str, Path]) -> None:
    git(anywhere["repo"], "checkout", "-qb", "next")
    (anywhere["bin"] / "ssh").write_text("#!/bin/sh\nexit 255\n")
    done = prepare(anywhere, "0.3.1.1", more=("--with", "0.2.1.0"))
    assert done.returncode != 0 and "the hub couldn't be asked" in done.stderr
    assert git(anywhere["repo"], "log", "-1", "--format=%s") == "signing is a stand-in"


def test_installing_waits_for_friday_to_quit_whatever_else_is_running(tmp_path: Path) -> None:
    """25 Dec: pgrep gave an error, not an answer (a program's command line had bytes that aren't text), and it was
    taken for "Friday has quit": the app was replaced under the running server, whose planner then failed 67 times."""
    script = (REPO / "Mac" / "build.sh").read_text()
    wait = re.search(r"^  for _ in \{1\.\.150\}; do\n.*?^  done\n", script, re.M | re.S)
    assert wait and "pgrep" in wait[0]
    asked = tmp_path / "asked"
    fake = (
        tmp_path / "pgrep"
    )  # an error, then Friday there twice, then gone; bytes that aren't text only trip a UTF-8 one
    fake.write_text(
        f'#!/bin/bash\necho "$LC_ALL" >> "{asked}"\n'
        f'case $(wc -l < "{asked}" | tr -d " ") in 1) exit 3;; 2|3) exit 0;; esac\nexit 1\n'
    )
    fake.chmod(0o755)
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "LC_ALL": "en_US.UTF-8", "APP_NAME": "Friday"}
    subprocess.run(["bash", "-euo", "pipefail", "-c", wait[0]], env=env, check=True, timeout=30)
    assert asked.read_text().split() == ["C"] * 4
