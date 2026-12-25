"""Friday for Linux's own scripts (H251–H254), run for real on a stand-in Friday: Linux/start.sh, which puts
a waiting version in and the one before back when a new one doesn't come up, and Linux/setup.sh with no systemd
(FRIDAY_NO_SYSTEMD=1: the files only; the service is tests/linux/'s, in containers). GNU coreutils' `mv -T` is in
both, so they run on Linux only: on debian, through remote-run, and on GitHub's Linux machines."""

import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from friday.core import data_copy, linux_app
from friday.sync import updates

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Friday for Linux's scripts run on Linux")
LINUX = Path(__file__).resolve().parents[1] / "Linux"


def stand_in(folder: Path, version: str) -> Path:
    """A Friday of this version as setup.sh and the updater leave one: its run.sh says it ran; its Python is there."""
    (folder / "friday" / "python" / "bin").mkdir(parents=True)
    python = folder / "friday" / "python" / "bin" / "python3.12"
    python.write_text("#!/bin/sh\n")
    python.chmod(0o755)
    (folder / "VERSION").write_text(f"{version}\n")
    run = folder / "run.sh"
    run.write_text(f'#!/bin/sh\necho "{version}" >> "$(dirname "$0")/../../ran"\n')
    run.chmod(0o755)
    for script in ("start.sh", "friday-open", "uninstall.sh", "setup.sh", "service.sh", "allow-window.sh"):
        (folder / script).write_bytes((LINUX / script).read_bytes())
        (folder / script).chmod(0o755)
    (folder / "friday.png").write_bytes(b"png")
    return folder


@pytest.fixture(autouse=True)
def nobodys_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRIDAY_DATA_DIR", str(tmp_path / "no-data"))  # never that of whoever runs these


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """Friday's folder with 0.7.7 current, as setup.sh leaves it."""
    folder = tmp_path / "friday-app"
    stand_in(folder / "versions" / "0.7.7", "0.7.7")
    (folder / "current").symlink_to("versions/0.7.7")
    (folder / "start.sh").write_bytes((LINUX / "start.sh").read_bytes())
    (folder / "start.sh").chmod(0o755)
    return folder


def start(root: Path) -> subprocess.CompletedProcess:
    """systemd starting Friday once."""
    return subprocess.run([root / "start.sh"], capture_output=True, text=True, timeout=30, check=True)


def ran(root: Path) -> list[str]:
    return (root / "ran").read_text().split() if (root / "ran").exists() else []


def staged(root: Path, version: str) -> Path:
    return stand_in(root / "updates" / version / f"friday-{version}", version)


def wait_for(root: Path, place: Path) -> None:
    (root / "pending").write_text(f"{place}\n")


def test_a_start_runs_the_current_version(root: Path) -> None:
    start(root)
    assert ran(root) == ["0.7.7"] and not (root / "trying").exists()


def test_a_waiting_version_goes_in_and_the_one_before_is_kept(root: Path) -> None:
    wait_for(root, staged(root, "0.7.8"))
    said = start(root)
    assert ran(root) == ["0.7.8"] and "updated from 0.7.7 to 0.7.8" in said.stderr
    assert os.readlink(root / "current") == "versions/0.7.8" and os.readlink(root / "previous") == "versions/0.7.7"
    assert not (root / "pending").exists() and (root / "trying").read_text().strip() == "1"
    assert not (root / "updates" / "0.7.8" / "friday-0.7.8").exists()


@pytest.mark.parametrize(("have", "new"), [("0.7.12", "0.9.0.1"), ("0.9.2.1", "0.9.3.1"), ("0.8.2.0", "0.8.3.0")])
def test_a_four_number_version_goes_in_as_any(root: Path, have: str, new: str) -> None:
    """22 Dec: since 16 Dec a version has four numbers, the last saying whose line it is, and start.sh still took three:
    every update a Linux test user's Friday downloaded was thrown away as "not a whole Friday", the old one started
    again, and the update offered again."""
    stand_in(root / "versions" / have, have)
    (root / "current").unlink()
    (root / "current").symlink_to(f"versions/{have}")
    wait_for(root, staged(root, new))
    said = start(root)
    assert ran(root) == [new] and f"updated from {have} to {new}" in said.stderr
    assert os.readlink(root / "current") == f"versions/{new}" and os.readlink(root / "previous") == f"versions/{have}"


def test_a_four_number_version_that_doesnt_come_up_is_put_back_by_its_whole_number(root: Path) -> None:
    """`failed` names it as the feed does, or it's offered again (commands/updates.py leaves out that one)."""
    wait_for(root, staged(root, "0.9.3.1"))
    for _ in range(3):
        start(root)
    assert ran(root) == ["0.9.3.1", "0.9.3.1", "0.7.7"] and (root / "failed").read_text().strip() == "0.9.3.1"


NUMBERS = {"0.7.12": True, "0.9.3.1": True, "0.8.3.0": True, "10.20.30.1": True, "0.9.3.2": False, "0.9.3.1.1": False,
           "0.9": False, "0.9.3.": False, "v0.9.3.1": False, "../0.9.3.1": False}  # fmt: skip


@pytest.mark.parametrize(("number", "good"), NUMBERS.items())
def test_start_sh_takes_the_versions_the_updater_does(root: Path, number: str, good: bool) -> None:
    """The updater checks a version before it leaves one waiting (core/linux_app.py) and start.sh again before it puts
    it in: where the two differ, an update downloads and is then thrown away."""
    place = staged(root, "0.7.8")
    (place / "VERSION").write_text(f"{number}\n")
    wait_for(root, place)
    start(root)
    assert bool(linux_app.VERSION.fullmatch(number)) is good
    assert (os.readlink(root / "current") == f"versions/{number}") is good


def test_a_new_version_that_doesnt_come_up_twice_is_put_back(root: Path) -> None:
    """The server clears `trying` once it answers (core/linux_app.py started); here it never does."""
    wait_for(root, staged(root, "0.7.8"))
    start(root)
    start(root)
    said = start(root)
    assert ran(root) == ["0.7.8", "0.7.8", "0.7.7"]
    assert "0.7.8 didn't start twice: back to 0.7.7" in said.stderr
    assert os.readlink(root / "current") == "versions/0.7.7" and not (root / "previous").exists()
    assert (root / "failed").read_text().strip() == "0.7.8" and not (root / "trying").exists()


def test_with_nothing_to_go_back_to_it_keeps_trying(root: Path) -> None:
    (root / "trying").write_text("5\n")
    start(root)
    assert ran(root) == ["0.7.7"] and (root / "trying").read_text().strip() == "6"


def test_a_garbled_count_counts_as_none(root: Path) -> None:
    (root / "trying").write_text("lots\n")
    start(root)
    assert (root / "trying").read_text().strip() == "1"


@pytest.mark.parametrize("how", ["outside", "no-python", "no-run", "bad-version", "missing"])
def test_only_a_whole_friday_unpacked_into_updates_goes_in(root: Path, tmp_path: Path, how: str) -> None:
    place = staged(root, "0.7.8")
    if how == "outside":
        place = stand_in(tmp_path / "elsewhere" / "friday-0.7.8", "0.7.8")
    elif how == "no-python":
        (place / "friday" / "python" / "bin" / "python3.12").unlink()
    elif how == "no-run":
        (place / "run.sh").unlink()
    elif how == "bad-version":
        (place / "VERSION").write_text("0.7.8; rm -rf ~\n")
    else:
        place = root / "updates" / "0.9.9" / "friday-0.9.9"
    wait_for(root, place)
    said = start(root)
    assert ran(root) == ["0.7.7"] and "isn't a whole Friday" in said.stderr
    assert os.readlink(root / "current") == "versions/0.7.7" and not (root / "pending").exists()


def test_the_same_version_again_replaces_itself_with_no_previous_of_itself(root: Path) -> None:
    wait_for(root, staged(root, "0.7.7"))
    start(root)
    assert os.readlink(root / "current") == "versions/0.7.7" and not (root / "previous").exists()


# Your data as it was before an update (24 Dec, the user's answer: an update that didn't start was put back, but the
# data had been changed for it by then). A Friday here runs the real core/data_copy.py with its Python.


def with_python(folder: Path) -> Path:
    """This Friday's Python is a real one, with Friday in it."""
    python = folder / "friday" / "python" / "bin" / "python3.12"
    python.write_text(f'#!/bin/sh\nPYTHONPATH="{Path(linux_app.__file__).parents[2]}" exec "{sys.executable}" "$@"\n')
    return folder


def in_friday(data: Path) -> list[str]:
    with sqlite3.connect(data / "friday.db") as conn:
        return [row[0] for row in conn.execute("SELECT title FROM items ORDER BY title")]


def add(data: Path, title: str) -> None:
    with sqlite3.connect(data / "friday.db") as conn:
        conn.execute("INSERT INTO items VALUES (?)", [title])


@pytest.fixture
def data(root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Your data: an essay, and the calendars Friday reads on this computer."""
    folder = tmp_path / "data"
    folder.mkdir()
    monkeypatch.setenv("FRIDAY_DATA_DIR", str(folder))
    with sqlite3.connect(folder / "friday.db") as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE items (title TEXT)")
    add(folder, "Essay")
    (folder / "linux-calendars.json").write_text("before")
    with_python(root / "versions" / "0.7.7")
    return folder


def changes_the_data(root: Path, version: str, then: str = "") -> Path:
    """A new version that changes your data for itself as it starts, and gets no further (or does `then`)."""
    place = with_python(staged(root, version))
    (place / "changes.py").write_text(
        "import os, sqlite3, sys\n"
        "folder = os.environ['FRIDAY_DATA_DIR']\n"
        "conn = sqlite3.connect(folder + '/friday.db')\n"
        "conn.execute('CREATE TABLE IF NOT EXISTS steps (n)')\n"
        "conn.execute('INSERT INTO steps VALUES (1)')\n"
        "conn.execute(\"UPDATE items SET title = title || ' (new)'\")\n"
        "conn.commit()\n"
        "open(folder + '/linux-calendars.json', 'w').write('after')\n"
        "os._exit(3)\n"  # its last changes still beside the database (-wal), as a crash leaves them
    )
    (place / "run.sh").write_text(
        f'#!/bin/bash\nHERE="$(dirname "$0")"\necho "{version}" >> "$HERE/../../ran"\n'
        f'"$HERE/friday/python/bin/python3.12" "$HERE/changes.py"\n{then}\nexit 0\n'
    )
    wait_for(root, place)
    return place


def test_an_update_that_doesnt_start_is_put_back_with_the_data_from_before_it(root: Path, data: Path) -> None:
    changes_the_data(root, "0.7.8")
    start(root)
    assert in_friday(data) == ["Essay (new)"]
    assert data_copy.note_in(data / "before-update").version == "0.7.8"
    start(root)
    said = start(root)
    assert ran(root) == ["0.7.8", "0.7.8", "0.7.7"]
    assert in_friday(data) == ["Essay"], "as it was before the update, not as its first start had left it"
    assert (data / "linux-calendars.json").read_text() == "before"
    assert "your data is as it was on" in said.stderr
    # what the new version had left is set aside, whole, not lost
    assert in_friday(data / "put-back" / "newer") == ["Essay (new) (new)"]
    assert (data / "put-back" / "newer" / "linux-calendars.json").read_text() == "after"
    assert data_copy.note_in(data / "put-back").version == "0.7.8"
    assert not (data / "before-update").exists() and not (root / "previous").exists()


def test_a_version_that_came_up_is_never_put_back_nor_your_data(root: Path, data: Path) -> None:
    changes_the_data(root, "0.7.8", then='[ -e "$HERE/../../slow" ] || rm -f "$HERE/../../trying"')
    (root / "slow").touch()  # its first start didn't come up, the second does
    start(root)
    (root / "slow").unlink()
    start(root)
    add(data, "Written since")
    for _ in range(3):
        start(root)
    assert any(title.startswith("Written since") for title in in_friday(data)), "each start of 0.7.8 marks it again"
    assert not (data / "put-back").exists()
    assert os.readlink(root / "current") == "versions/0.7.8"


def test_a_version_installed_from_the_terminal_or_a_package_goes_back_with_the_data_too(
    data: Path, root: Path, tmp_path: Path
) -> None:
    home = tmp_path / "home"
    place = changes_the_data(root, "0.7.8")
    (root / "pending").unlink()
    assert setup(place, root, home).returncode == 0
    for _ in range(3):
        start(root)
    assert ran(root) == ["0.7.8", "0.7.8", "0.7.7"] and in_friday(data) == ["Essay"]


def test_with_no_copy_the_version_goes_back_all_the_same(root: Path, data: Path) -> None:
    """The version before is from before copies were made, or none could be: as it was until then."""
    changes_the_data(root, "0.7.8")
    (root / "versions" / "0.7.7" / "friday" / "python" / "bin" / "python3.12").write_text("#!/bin/sh\nexit 1\n")
    for _ in range(3):
        start(root)
    assert ran(root) == ["0.7.8", "0.7.8", "0.7.7"] and (root / "failed").read_text().strip() == "0.7.8"
    assert in_friday(data) == ["Essay (new) (new)"] and not (data / "put-back").exists()


# start.sh cut short, by the power or a shutdown, as it runs each of these: the next start goes on from there
CUT = ["ln", "mv", "rm", "python"]


@pytest.mark.parametrize("nth", range(1, 6))
@pytest.mark.parametrize("before", [True, False])
@pytest.mark.parametrize("command", CUT)
@pytest.mark.parametrize("cut_at", ["putting it in", "putting it back"])
def test_cut_short_anywhere_it_goes_on_from_there(
    root: Path, data: Path, tmp_path: Path, command: str, nth: int, before: bool, cut_at: str
) -> None:
    """Whatever was done: one whole Friday runs in the end, on the data from before the update, and never the version
    before on data that was changed for the new one."""
    changes_the_data(root, "0.7.8")
    if cut_at == "putting it back":
        start(root)
        start(root)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    python = root / "versions" / "0.7.7" / "friday" / "python" / "bin" / "python3.12"
    was = python.read_bytes()
    real = str(shutil.copy2(python, python.with_name("whole"))) if command == "python" else shutil.which(command)
    wrapped = python if command == "python" else bin_ / command
    first = "" if before else f'"{real}" "$@"; '
    wrapped.write_text(
        f'#!/bin/sh\necho x >> "{bin_}/count"\n'
        f'if [ "$(wc -l < "{bin_}/count")" -eq {nth} ]; then {first}kill -9 $PPID; exit 1; fi\nexec "{real}" "$@"\n'
    )
    wrapped.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}"}
    subprocess.run([root / "start.sh"], env=env, capture_output=True, timeout=60)
    python.write_bytes(was)
    for _ in range(4):
        start(root)
        on = os.readlink(root / "current").removeprefix("versions/")
        # the version before only ever runs on the data as it was
        assert on == "0.7.8" or in_friday(data) == ["Essay"]
    assert ran(root)[-1] == "0.7.7" and in_friday(data) == ["Essay"]
    assert (data / "linux-calendars.json").read_text() == "before"
    assert not (root / "trying").exists()
    assert not (root / "previous").exists() or os.readlink(root / "previous") == os.readlink(root / "current")
    if "0.7.8" in ran(root):
        assert (root / "failed").read_text().strip() == "0.7.8" and data_copy.note_in(data / "put-back").version


def full(root: Path) -> subprocess.CompletedProcess:
    """A start with a disk that has no room: every write fails, as on one (EFBIG here, for ENOSPC); names still go."""
    code = (
        "import os, resource, signal, sys\n"
        "signal.signal(signal.SIGXFSZ, signal.SIG_IGN)\n"
        "resource.setrlimit(resource.RLIMIT_FSIZE, (0, resource.RLIM_INFINITY))\n"
        "os.execv(sys.argv[1], sys.argv[1:])\n"
    )
    return subprocess.run([sys.executable, "-c", code, root / "start.sh"], capture_output=True, text=True, timeout=60)


def noted(root: Path, name: str) -> str:
    place = root / name
    return os.readlink(place) if place.is_symlink() else place.read_text().strip()


def test_on_a_full_disk_an_update_still_goes_back_with_the_data(root: Path, data: Path) -> None:
    """The count of its starts was written as nothing then, so it was tried for ever."""
    changes_the_data(root, "0.7.8")
    start(root)
    (root / "versions" / "0.7.8" / "run.sh").write_text("#!/bin/sh\nexit 3\n")  # nor can it say it ran
    full(root)
    assert noted(root, "trying") == "2" and in_friday(data) == ["Essay (new)"]
    full(root)
    assert os.readlink(root / "current") == "versions/0.7.7" and not os.path.lexists(root / "trying")
    assert noted(root, "failed") == "0.7.8" and in_friday(data) == ["Essay"]


def test_on_a_disk_full_from_the_start_the_update_goes_in_without_a_copy_and_back(root: Path, data: Path) -> None:
    place = changes_the_data(root, "0.7.8")
    (place / "run.sh").write_text("#!/bin/sh\nexit 3\n")
    said = full(root)
    assert "no copy of your data was made before 0.7.8" in said.stderr
    assert os.readlink(root / "current") == "versions/0.7.8" and noted(root, "trying") == "1"
    assert not (data / "before-update").exists() and not list(data.glob(".before-update*")), "nothing half made"
    for _ in range(2):
        full(root)
    assert os.readlink(root / "current") == "versions/0.7.7" and noted(root, "failed") == "0.7.8"
    assert in_friday(data) == ["Essay"]


def test_what_a_full_disk_left_is_read_by_everyone_who_asks(tmp_path: Path) -> None:
    """The package (Linux/package/open) put a version that hadn't started here in again: it saw no word of that."""
    opt, root = package(tmp_path, "0.9.3.1", files=5), tmp_path / "home" / ".local" / "share" / "friday-app"
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    package(tmp_path, "0.9.4.1", files=5)
    (root / "failed").symlink_to("0.9.4.1")
    said = subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60, capture_output=True, text=True)
    assert "Getting Friday ready" not in said.stderr
    for script in ("friday-open", "setup.sh", "package/open"):
        for line in (LINUX / script).read_text().splitlines():
            assert not ("$ROOT/failed" in line and "cat " in line and "readlink" not in line), f"{script}: {line}"
            assert '[ -f "$ROOT/trying"' not in line, f"{script}: {line}"


# setup.sh, the files only


UNIT = f"friday-test-{os.getpid()}"  # never the person's own Friday's name, on a machine that has one


def setup(folder: Path, root: Path, home: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "HOME": str(home), "FRIDAY_APP_ROOT": str(root), "FRIDAY_NO_SYSTEMD": "1",
           "XDG_DATA_HOME": str(home / ".local" / "share"), "XDG_CONFIG_HOME": str(home / ".config"),
           "FRIDAY_UNIT": UNIT, "FRIDAY_PROC": str(home / "no-proc")}  # fmt: skip
    return subprocess.run([folder / "setup.sh", *args], capture_output=True, text=True, timeout=60, env=env)


def test_setup_installs_a_version_and_a_second_one_keeps_the_first_as_previous(tmp_path: Path) -> None:
    home, root = tmp_path / "home", tmp_path / "home" / ".local" / "share" / "friday-app"
    first = stand_in(tmp_path / "unpacked" / "friday-0.7.7", "0.7.7")
    said = setup(first, root, home)
    assert said.returncode == 0, said.stderr
    assert os.readlink(root / "current") == "versions/0.7.7" and (root / "versions" / "0.7.7" / "run.sh").is_file()
    assert all(os.access(root / s, os.X_OK) for s in ("start.sh", "friday-open", "uninstall.sh"))
    menu = (home / ".local" / "share" / "applications" / f"{UNIT}.desktop").read_text()
    assert f'Exec="{root}/friday-open"' in menu and f"Icon={root}/friday.png" in menu
    second = stand_in(tmp_path / "unpacked" / "friday-0.7.8", "0.7.8")
    assert setup(second, root, home).returncode == 0
    assert os.readlink(root / "current") == "versions/0.7.8" and os.readlink(root / "previous") == "versions/0.7.7"
    again = setup(second, root, home)  # the same version again: nothing breaks, previous stays
    assert again.returncode == 0 and os.readlink(root / "previous") == "versions/0.7.7"


@pytest.mark.parametrize("same_disk", [True, False])
def test_setup_links_what_was_unpacked_and_copies_only_from_another_disk(tmp_path: Path, same_disk: bool) -> None:
    """22 Dec: a gigabyte was unpacked and then copied, so the first open took twice as long as it had to."""
    home, root = tmp_path / "home", tmp_path / "home" / ".local" / "share" / "friday-app"
    folder = stand_in(tmp_path / "unpacked" / "friday-0.7.7", "0.7.7")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    if not same_disk:  # cp as it is there: some of it made before it says it can't link
        (bin_ / "cp").write_text(
            '#!/bin/bash\n[ "$1" = -al ] && mkdir -p "$3/run.sh" && echo "Invalid cross-device link" >&2 && exit 1\n'
            f'exec {shutil.which("cp")} "$@"\n'
        )
        (bin_ / "cp").chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(home), "FRIDAY_APP_ROOT": str(root),
           "FRIDAY_NO_SYSTEMD": "1", "FRIDAY_UNIT": UNIT, "FRIDAY_PROC": str(home / "no-proc"),
           "XDG_DATA_HOME": str(home / ".local" / "share"), "XDG_CONFIG_HOME": str(home / ".config")}  # fmt: skip
    said = subprocess.run([folder / "setup.sh"], capture_output=True, text=True, timeout=60, env=env)
    assert said.returncode == 0, said.stderr
    there, unpacked = root / "versions" / "0.7.7" / "run.sh", folder / "run.sh"
    assert there.read_bytes() == unpacked.read_bytes()
    assert (there.stat().st_ino == unpacked.stat().st_ino) is same_disk
    assert sorted(p.name for p in (root / "versions").iterdir()) == ["0.7.7"]


def person(tmp_path: Path) -> dict[str, str]:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    return {**os.environ, "HOME": str(home), "FRIDAY_NO_SYSTEMD": "1", "FRIDAY_UNIT": UNIT,
            "FRIDAY_PROC": str(home / "no-proc"), "XDG_DATA_HOME": str(home / ".local" / "share"),
            "XDG_CONFIG_HOME": str(home / ".config"), "XDG_CACHE_HOME": str(home / ".cache"),
            "FRIDAY_PACKAGE": str(tmp_path / "opt" / "friday")}  # fmt: skip


def package(tmp_path: Path, version: str, files: int = 3000) -> Path:
    """/opt/friday as the .deb and .rpm leave it (Linux/packages.sh), with enough in it that two opens overlap."""
    folder = stand_in(tmp_path / "making" / f"friday-{version}", version)
    for n in range(files):
        (folder / "friday" / f"{n}").write_bytes(b"x" * 64)
    (folder / "friday-open").write_text(f'#!/bin/sh\necho "{version} $*" >> "$HOME/opened"\n')
    opt = tmp_path / "opt" / "friday"
    opt.mkdir(parents=True, exist_ok=True)
    subprocess.run(["tar", "-czf", opt / "friday.tar.gz", "-C", folder.parent, folder.name], check=True)
    (opt / "VERSION").write_text(f"{version}\n")
    (opt / "open").write_bytes((LINUX / "package" / "open").read_bytes())
    (opt / "open").chmod(0o755)
    return opt


def whole(tmp_path: Path, version: str, files: int = 3000) -> bool:
    root = tmp_path / "home" / ".local" / "share" / "friday-app"
    there = len(list((root / "current" / "friday").glob("[0-9]*")))
    return (root / "current" / "VERSION").read_text().strip() == version and there == files and (
        [p.name for p in (root / "versions").iterdir()] == [version]
    )  # fmt: skip


@pytest.mark.parametrize("apart", [0.0, 0.15, 0.6])
def test_opened_twice_before_its_ready_its_installed_once_and_opens(tmp_path: Path, apart: float) -> None:
    """22 Dec, the review: a second click while the first open was still installing left half a Friday for good."""
    opt = package(tmp_path, "0.9.3.1")
    clicks = []
    for _ in range(3):
        clicks.append(subprocess.Popen([opt / "open", "todo"], env=person(tmp_path), stderr=subprocess.PIPE, text=True))
        time.sleep(apart)
    said = [click.communicate(timeout=60)[1] for click in clicks]
    assert [click.returncode for click in clicks] == [0, 0, 0], said
    assert whole(tmp_path, "0.9.3.1")
    assert (tmp_path / "home" / "opened").read_text().splitlines() == ["0.9.3.1 todo"] * 3
    assert sum("Getting Friday ready" in words for words in said) == 1, "the others find it done"
    assert not list((tmp_path / "home" / ".cache").glob("friday-setup.*/")), "nothing unpacked is left"


@pytest.mark.parametrize("gone", ["run.sh", "friday/python/bin/python3.12", "VERSION"])
def test_half_a_friday_is_put_right_by_opening_it(tmp_path: Path, gone: str) -> None:
    opt = package(tmp_path, "0.9.3.1", files=5)
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    (tmp_path / "home" / ".local" / "share" / "friday-app" / "current" / gone).unlink()
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    assert whole(tmp_path, "0.9.3.1", files=5)
    assert (tmp_path / "home" / ".local" / "share" / "friday-app" / "current" / gone).exists()


def test_the_package_and_the_terminals_line_at_once_leave_one_whole_friday(tmp_path: Path) -> None:
    opt = package(tmp_path, "0.9.3.1")
    line = tmp_path / "making" / "friday-0.9.3.1" / "setup.sh"
    both = [subprocess.Popen([c], env=person(tmp_path), stderr=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            for c in (opt / "open", line, line)]  # fmt: skip
    said = [p.communicate(timeout=60) for p in both]
    assert [p.returncode for p in both] == [0, 0, 0], said
    assert whole(tmp_path, "0.9.3.1")


def test_nothing_waits_on_the_window_that_setup_opened(tmp_path: Path) -> None:
    """Held open by the window, the lock would keep the next setup waiting for as long as Friday is open."""
    opt = package(tmp_path, "0.9.3.1", files=5)
    window = tmp_path / "making" / "friday-0.9.3.1" / "friday-open"
    window.write_text("#!/bin/sh\nsleep 20\n")
    subprocess.run(["tar", "-czf", opt / "friday.tar.gz", "-C", window.parent.parent, window.parent.name], check=True)
    first = subprocess.Popen([opt / "open"], env=person(tmp_path), stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and subprocess.run(["pgrep", "-P", str(first.pid), "sleep"],
                                                         capture_output=True).returncode:  # fmt: skip
        time.sleep(0.1)
    began = time.monotonic()
    subprocess.run([window.parent / "setup.sh", "--no-open"], env=person(tmp_path), check=True, timeout=15)
    assert time.monotonic() - began < 10
    first.kill()


@pytest.mark.parametrize("number", ["0.9.3.0", "0.9.3.1", "0.7.1"])
def test_the_number_is_said_as_everywhere_else(tmp_path: Path, number: str) -> None:
    home, root = tmp_path / "home", tmp_path / "home" / ".local" / "share" / "friday-app"
    said = setup(stand_in(tmp_path / "u" / f"friday-{number}", number), root, home)
    assert f"Installing Friday {updates.shown(number)} in" in said.stdout, said.stdout


def test_the_service_starts_friday_on_the_port_thats_its(tmp_path: Path) -> None:
    version = tmp_path / "friday-app" / "versions" / "9"
    (version / "friday" / "python" / "bin").mkdir(parents=True)
    (version / "run.sh").write_bytes((LINUX / "run.sh").read_bytes())
    (version / "run.sh").chmod(0o755)
    (version / "app.env").write_text("FRIDAY_APP_VERSION=9\n")
    python = version / "friday" / "python" / "bin" / "python3.12"
    python.write_text('#!/bin/sh\n[ "$2" = port ] && { echo 8767; exit 0; }\necho "$*"\n')
    python.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k != "FRIDAY_PORT"}
    ran = subprocess.run([version / "run.sh"], env=env, capture_output=True, text=True, timeout=20)
    assert ran.stdout.strip() == "-P -m friday.server.main serve --port 8767", ran.stderr
    ran = subprocess.run([version / "run.sh"], env={**env, "FRIDAY_PORT": "9100"}, capture_output=True, text=True)
    assert ran.stdout.strip() == "-P -m friday.server.main serve --port 9100"
    python.write_text('#!/bin/sh\n[ "$2" = port ] && exit 1\necho "$*"\n')  # what picks it fails: as it was before
    ran = subprocess.run([version / "run.sh"], env=env, capture_output=True, text=True, timeout=20)
    assert ran.stdout.strip() == "-P -m friday.server.main serve"


def test_every_script_starts_fridays_python_away_from_your_own_files() -> None:
    """23 Dec, the audit: systemd starts Friday in your home folder, and `python -m` looks there first: a random.py or
    calendar.py of yours was run in place of Python's, and Friday never started."""
    scripts = [p for p in [*LINUX.glob("*.sh"), LINUX / "friday-open", *LINUX.glob("package/*")] if p.is_file()]
    found = [(p.name, line.strip()) for p in scripts for line in p.read_text().splitlines()
             if "-m friday." in line and not line.lstrip().startswith("#")]  # fmt: skip
    assert {name for name, _ in found} >= {"run.sh", "setup.sh", "friday-open"}
    assert [f for f in found if "-P -m friday." not in f[1]] == []


OWN = {"PYTHONPATH": "/home/ana/code", "PYTHONHOME": "/home/ana/python"}


def test_your_own_python_settings_never_reach_fridays(root: Path, systemd: tuple) -> None:
    """23 Dec, the second audit: a PYTHONPATH in ~/.profile reaches the service, and a calendar.py on it was run in
    place of Python's; a PYTHONHOME stops it starting at all. The Mac app leaves both out (Mac/Sources/Server.swift)."""
    env, *_ = systemd
    here = root / "versions" / "0.7.7"
    (here / "run.sh").write_bytes((LINUX / "run.sh").read_bytes())
    (here / "app.env").write_text("FRIDAY_APP_VERSION=0.7.7\n")
    says = '#!/bin/sh\nenv | grep "^PYTHON" | sort >> "$FRIDAY_APP_PATH/python-$(basename -- "$1")"\n'
    (here / "friday" / "python" / "bin" / "python3.12").write_text(says)
    subprocess.run([root / "start.sh"], env={**env, **OWN}, check=True, timeout=30)
    for ran in (root / "python-ask.py", root / "python--P"):  # finding its port, and the server
        assert ran.read_text().split() == ["PYTHONDONTWRITEBYTECODE=1", "PYTHONNOUSERSITE=1"], ran.name


@pytest.mark.parametrize("script", ["run.sh", "setup.sh", "friday-open", "start.sh"])
def test_every_script_leaves_them_out_before_it_runs_python(script: str) -> None:
    """Packages of your own (~/.local/lib/python3.12, what Ubuntu 24.04's pip fills) came before Friday's in its first
    setup, which only run.sh kept out: an old one there and Friday was never set up."""
    lines = [line for line in (LINUX / script).read_text().splitlines() if not line.lstrip().startswith("#")]
    first = next(n for n, line in enumerate(lines) if "ask.py" in line or "-m friday." in line)
    before = "\n".join(lines[:first])
    assert "unset PYTHONPATH PYTHONHOME" in before and "PYTHONNOUSERSITE=1" in before


def test_setup_clears_what_an_earlier_friday_left_waiting(tmp_path: Path) -> None:
    home, root = tmp_path / "home", tmp_path / "app" / "friday-app"
    root.mkdir(parents=True)
    for leftover in ("trying", "pending", "failed"):
        (root / leftover).write_text("x\n")
    assert setup(stand_in(tmp_path / "u" / "friday-0.7.7", "0.7.7"), root, home).returncode == 0
    assert not any((root / leftover).exists() for leftover in ("trying", "pending", "failed"))


def test_a_version_installed_over_another_that_doesnt_come_up_is_put_back(tmp_path: Path) -> None:
    """22 Dec, the review: only the updater's were; a newer package or the install line left one that never came up.
    `trying` is cleared by the server once it answers, so here it never does."""
    home, root = tmp_path / "home", tmp_path / "app" / "friday-app"
    for version in ("0.7.7", "0.7.8"):
        assert setup(stand_in(tmp_path / version / f"friday-{version}", version), root, home).returncode == 0
    for _ in range(3):
        start(root)
    assert ran(root) == ["0.7.8", "0.7.8", "0.7.7"] and (root / "failed").read_text().strip() == "0.7.8"


def test_a_package_opened_and_not_needed_isnt_put_in_later(tmp_path: Path) -> None:
    """24 Dec, the audit: installed beside a Friday no older than it, the package was put in once its person had left
    the test users for everyone's version, whose number is lower. One you install after that still is."""
    opt, root = package(tmp_path, "0.9.3.1", files=5), tmp_path / "home" / ".local" / "share" / "friday-app"
    line = tmp_path / "making" / "friday-0.9.3.1" / "setup.sh"  # the install line put it in
    subprocess.run([line, "--no-open"], env=person(tmp_path), check=True, timeout=60, capture_output=True)
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    (root / "current" / "VERSION").write_text("0.8.4.0\n")
    said = subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60, capture_output=True, text=True)
    assert "Getting Friday ready" not in said.stderr
    assert (root / "current" / "VERSION").read_text().strip() == "0.8.4.0"
    package(tmp_path, "0.9.4.1", files=5)
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    assert (root / "current" / "VERSION").read_text().strip() == "0.9.4.1"


def test_a_package_that_didnt_come_up_isnt_put_in_again_at_each_opening(tmp_path: Path) -> None:
    opt, root = package(tmp_path, "0.9.3.1", files=5), tmp_path / "home" / ".local" / "share" / "friday-app"
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    package(tmp_path, "0.9.4.1", files=5)
    (root / "failed").write_text("0.9.4.1\n")  # as start.sh leaves it, 0.9.3.1 back
    said = subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60, capture_output=True, text=True)
    assert "Getting Friday ready" not in said.stderr and whole(tmp_path, "0.9.3.1", files=5)
    package(tmp_path, "0.9.5.1", files=5)
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    assert (root / "current" / "VERSION").read_text().strip() == "0.9.5.1"


def test_a_package_that_cant_be_put_in_says_why_and_opens_the_friday_they_had(tmp_path: Path) -> None:
    opt = package(tmp_path, "0.9.3.1", files=5)
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    package(tmp_path, "0.9.4.1", files=5)
    (opt / "friday.tar.gz").write_bytes(b"cut short")
    said = subprocess.run([opt / "open", "todo"], env=person(tmp_path), timeout=60, capture_output=True, text=True)
    assert said.returncode == 0 and "couldn't be unpacked" in said.stderr
    assert (tmp_path / "home" / "opened").read_text().splitlines()[-1] == "0.9.3.1 todo"


def test_the_same_version_installed_again_has_nothing_to_go_back_to(tmp_path: Path) -> None:
    home, root = tmp_path / "home", tmp_path / "app" / "friday-app"
    for n in range(2):
        assert setup(stand_in(tmp_path / str(n) / "friday-0.7.7", "0.7.7"), root, home).returncode == 0
    assert not (root / "trying").exists()


def leaves_the_test_users(root: Path, version: str) -> None:
    """The updater's half, for real: everyone's version, whose number is lower (sync/updates.py), put in by start.sh."""
    (root / "start.sh").write_bytes((LINUX / "start.sh").read_bytes())
    wait_for(root, staged(root, version))
    start(root)
    (root / "trying").unlink()  # it came up


def test_someone_who_left_the_test_users_stays_on_the_version_they_took(tmp_path: Path) -> None:
    """23 Dec, the audit: the .deb's test version, its number higher than everyone's, was put back over it at every
    opening, and Friday then offered everyone's again."""
    opt, root = package(tmp_path, "0.9.2.1", files=5), tmp_path / "home" / ".local" / "share" / "friday-app"
    here = root / "current" / "VERSION"
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    leaves_the_test_users(root, "0.8.4.0")
    for _ in range(2):
        said = subprocess.run(
            [opt / "open"], env=person(tmp_path), check=True, timeout=60, capture_output=True, text=True
        )
        assert "Getting Friday ready" not in said.stderr and here.read_text().strip() == "0.8.4.0"
    package(tmp_path, "0.9.4.1", files=5)  # one they then installed is theirs to have
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    assert here.read_text().strip() == "0.9.4.1"
    leaves_the_test_users(root, "0.8.5.0")
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    assert here.read_text().strip() == "0.8.5.0"


def test_a_package_older_than_what_friday_updated_itself_to_never_goes_in(tmp_path: Path) -> None:
    opt, root = package(tmp_path, "0.9.2.1", files=5), tmp_path / "home" / ".local" / "share" / "friday-app"
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    leaves_the_test_users(root, "0.9.5.1")  # only updated, that is
    package(tmp_path, "0.9.3.1", files=5)  # newer than the last package, older than this
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    assert (root / "current" / "VERSION").read_text().strip() == "0.9.5.1"


def test_a_package_that_couldnt_be_put_in_is_tried_again(tmp_path: Path) -> None:
    opt, root = package(tmp_path, "0.9.3.1", files=5), tmp_path / "home" / ".local" / "share" / "friday-app"
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    package(tmp_path, "0.9.4.1", files=5)
    whole_one = (opt / "friday.tar.gz").read_bytes()
    (opt / "friday.tar.gz").write_bytes(b"cut short")  # a full disk, this once
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    (opt / "friday.tar.gz").write_bytes(whole_one)
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    assert (root / "current" / "VERSION").read_text().strip() == "0.9.4.1"


@pytest.mark.parametrize(("ended", "sets_up"), [(0, False), (4, True), (1, False), (124, False)])
def test_installing_again_sets_friday_up_only_where_it_says_it_isnt(
    tmp_path: Path, systemd: tuple, ended: int, sets_up: bool
) -> None:
    """23 Dec, the audit: setup.sh's half of tests/test_linux_open.py's: installed again on a busy computer, Friday's
    sleep times and time zone were the first start's again."""
    env, _, asked = systemd
    folder, root = stand_in(tmp_path / "u" / "friday-0.7.7", "0.7.7"), tmp_path / "app" / "friday-app"
    ran = tmp_path / "python-ran"
    python = folder / "friday" / "python" / "bin" / "python3.12"
    python.write_text(f'#!/bin/sh\necho "$*" >> "{ran}"\ncase "$2" in status) echo 7 ;; ready) exit {ended} ;; esac\n')
    home = tmp_path / "home"
    home.mkdir()
    ours = {"HOME": str(home), "FRIDAY_APP_ROOT": str(root), "FRIDAY_UNIT": UNIT, "FRIDAY_PROC": str(home / "no-proc"),
            "XDG_DATA_HOME": str(home / ".local" / "share")}  # fmt: skip
    env.pop("FRIDAY_NO_SYSTEMD", None)
    said = subprocess.run(
        [folder / "setup.sh", "--no-open"], env={**env, **ours}, capture_output=True, text=True, timeout=60
    )
    assert said.returncode == 0 and f"--user restart {UNIT}.service" in asked.read_text(), said.stderr
    init = "-P -m friday.server.main init --bedtime 23:30 --wake 07:30"
    assert [line for line in ran.read_text().splitlines() if " init " in line] == ([init] if sets_up else [])


def removed(tmp_path: Path, *people: tuple[str, int]) -> list[str]:
    """The package taken off, as root does it, with these people on the computer: whose Friday went."""
    tools = tmp_path / "tools"
    tools.mkdir(exist_ok=True)
    known = "".join(f"{name}:x:{uid}:{uid}::{tmp_path / name}:/bin/bash\n" for name, uid in people)
    (tools / "getent").write_text(f"#!/bin/sh\nprintf '{known}'\n")
    (tools / "runuser").write_text(f'#!/bin/sh\necho "$2" >> {tmp_path}/went.txt\n')
    (tools / "apparmor_parser").write_text("#!/bin/sh\n")
    for tool in tools.iterdir():
        tool.chmod(0o755)
    env = {**os.environ, "PATH": f"{tools}:{os.environ['PATH']}", "FRIDAY_PROFILE": str(tmp_path / "profile")}
    subprocess.run(["sh", str(LINUX / "package" / "removing")], env=env, check=True, timeout=20)
    went = tmp_path / "went.txt"
    return went.read_text().split() if went.exists() else []


def test_taking_off_the_package_takes_only_the_fridays_it_put_in(tmp_path: Path) -> None:
    """22 Dec, the review: someone who had installed Friday from the terminal, then tried the package, lost both."""
    (tmp_path / "profile").write_text("")
    for name, marked in (("ana", True), ("ben", False), ("daemon", True)):
        root = tmp_path / name / ".local" / "share" / "friday-app"
        root.mkdir(parents=True)
        (root / "uninstall.sh").write_text("#!/bin/sh\n")
        (root / "uninstall.sh").chmod(0o755)
        (root / "from-package").write_text("") if marked else None
    assert removed(tmp_path, ("ana", 1000), ("ben", 1001), ("daemon", 2), ("cy", 1002)) == ["ana"]
    assert (tmp_path / "profile").exists(), "Ben's window still needs it"
    (tmp_path / "went.txt").unlink()
    assert removed(tmp_path, ("ana", 1000)) == ["ana"]
    assert not (tmp_path / "profile").exists()


def test_whose_a_friday_is_who_put_it_in_first(tmp_path: Path) -> None:
    opt, root = package(tmp_path, "0.9.3.1", files=5), tmp_path / "home" / ".local" / "share" / "friday-app"
    line = tmp_path / "making" / "friday-0.9.3.1" / "setup.sh"
    subprocess.run([opt / "open"], env=person(tmp_path), check=True, timeout=60)
    assert (root / "from-package").exists()
    subprocess.run([package(tmp_path, "0.9.4.1", files=5) / "open"], env=person(tmp_path), check=True, timeout=60)
    assert (root / "from-package").exists(), "a newer package's, still the package's"
    subprocess.run([line, "--no-open"], env=person(tmp_path), check=True, timeout=60, capture_output=True)
    assert not (root / "from-package").exists(), "the install line, run by hand: yours"
    subprocess.run([package(tmp_path, "0.9.5.1", files=5) / "open"], env=person(tmp_path), check=True, timeout=60)
    assert not (root / "from-package").exists(), "a newer package puts its version in, and it's still yours"


@pytest.mark.parametrize("bad", ["short", "has space here and more", "semi;colon-1234567890", '"quote"1234567890123'])
def test_setup_takes_only_a_pass_as_the_page_gives_it(tmp_path: Path, bad: str) -> None:
    root = tmp_path / "app" / "friday-app"
    said = setup(stand_in(tmp_path / "u" / "friday-0.7.7", "0.7.7"), root, tmp_path / "home", "--pass", bad)
    assert said.returncode == 1 and "isn't a pass" in said.stderr and not root.exists()


def test_setup_says_when_its_not_a_whole_friday(tmp_path: Path) -> None:
    folder = stand_in(tmp_path / "u" / "friday-0.7.7", "0.7.7")
    (folder / "friday" / "python" / "bin" / "python3.12").unlink()
    said = setup(folder, tmp_path / "app" / "friday-app", tmp_path / "home")
    assert said.returncode == 1 and "isn't a whole Friday" in said.stderr


def test_uninstall_removes_friday_and_keeps_the_data(tmp_path: Path) -> None:
    home, root = tmp_path / "home", tmp_path / "home" / ".local" / "share" / "friday-app"
    assert setup(stand_in(tmp_path / "u" / "friday-0.7.7", "0.7.7"), root, home).returncode == 0
    data = home / ".local" / "share" / "friday" / "friday.db"
    data.parent.mkdir(parents=True)
    data.write_text("yours")
    env = {**os.environ, "HOME": str(home), "XDG_DATA_HOME": str(home / ".local" / "share"),
           "XDG_CONFIG_HOME": str(home / ".config"), "FRIDAY_UNIT": UNIT}  # fmt: skip
    assert (home / ".local" / "share" / "applications" / f"{UNIT}.desktop").exists()
    said = subprocess.run([root / "uninstall.sh"], capture_output=True, text=True, timeout=30, env=env)
    assert said.returncode == 0 and not root.exists() and data.read_text() == "yours"
    assert not (home / ".local" / "share" / "applications" / f"{UNIT}.desktop").exists()


def test_uninstall_refuses_a_folder_that_isnt_fridays(tmp_path: Path) -> None:
    other = tmp_path / "Documents"
    other.mkdir()
    (other / "uninstall.sh").write_bytes((LINUX / "uninstall.sh").read_bytes())
    (other / "uninstall.sh").chmod(0o755)
    env = {**os.environ, "HOME": str(tmp_path), "FRIDAY_UNIT": UNIT}
    said = subprocess.run([other / "uninstall.sh"], capture_output=True, text=True, timeout=30, env=env)
    assert said.returncode == 1 and other.exists() and "isn't Friday's folder" in said.stderr


# The service (7 Dec, the user: "every time a user tries to kill the process it regenerates, the server should not be
# like that, it should be able to be killed and started"): started again only after a crash or for an update; an
# install from before has it brought up to date at its next start. systemd itself: tests/linux/systemd.sh.

# What 0.7.9's setup.sh wrote: Friday started again whatever ended it.
OLD_UNIT = """[Unit]
Description=Friday, your week planned

[Service]
ExecStart="{root}/start.sh"
Environment=FRIDAY_UNIT=friday

# Friday's updater stops the server once a new version waits: start.sh puts it in on the way back up.
Restart=always
RestartSec=2

[Install]
WantedBy=default.target
"""


def unit(root: Path, port: str = "") -> str:
    return subprocess.run([LINUX / "service.sh", "unit", str(root), "friday"], capture_output=True, text=True,
                          check=True, env=os.environ | {"FRIDAY_PORT": port}).stdout  # fmt: skip


@pytest.fixture
def systemd(tmp_path: Path) -> tuple[dict[str, str], Path, Path]:
    """A stand-in systemctl that notes what it's asked, and where the person's services are."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "systemctl").write_text('#!/bin/sh\necho "$*" >> "$(dirname "$0")/asked"\n')
    (bin_ / "systemctl").chmod(0o755)
    units = tmp_path / "config" / "systemd" / "user"
    units.mkdir(parents=True)
    env = os.environ | {"XDG_CONFIG_HOME": str(tmp_path / "config"), "PATH": f"{bin_}:{os.environ['PATH']}"}
    env.pop("FRIDAY_PORT", None)
    return env, units / "friday.service", bin_ / "asked"


def test_the_service_starts_friday_again_only_after_a_crash_or_for_an_update(tmp_path: Path) -> None:
    from friday.core.linux_app import RESTART

    lines = unit(tmp_path / "friday-app").splitlines()
    assert "Restart=on-failure" in lines and f"RestartForceExitStatus={RESTART}" in lines  # the updater's end
    assert "SuccessExitStatus=SIGKILL" in lines  # kill -9 is a stop too (kill and Ctrl-C are, to systemd)
    assert not any(line.startswith("Restart=") and line != "Restart=on-failure" for line in lines)
    assert f'ExecStart="{tmp_path}/friday-app/start.sh"' in lines and "Environment=FRIDAY_UNIT=friday" in lines
    assert not any("FRIDAY_PORT" in line for line in lines)
    assert "Environment=FRIDAY_PORT=8799" in unit(tmp_path, port="8799").splitlines()


def test_a_start_brings_an_install_from_before_up_to_date(root: Path, systemd: tuple) -> None:
    env, service, asked = systemd
    service.write_text(OLD_UNIT.format(root=root))
    (root / "start.sh").write_text("#!/bin/bash\n# 0.7.9's\n")
    said = subprocess.run([root / "current" / "service.sh", "refresh", str(root), "friday"], env=env,
                          capture_output=True, text=True, check=True)  # fmt: skip
    assert service.read_text() == unit(root) and "Restart=always" not in service.read_text()
    assert asked.read_text().splitlines() == ["--user daemon-reload"] and "brought up to date" in said.stderr
    for script in ("start.sh", "friday-open", "uninstall.sh"):  # setup.sh alone wrote them before
        assert (root / script).read_bytes() == (LINUX / script).read_bytes(), script
        assert os.access(root / script, os.X_OK)
    asked.unlink()
    again = subprocess.run([root / "current" / "service.sh", "refresh", str(root), "friday"], env=env,
                           capture_output=True, text=True, check=True)  # fmt: skip
    assert not asked.exists() and again.stderr == ""  # up to date: nothing written, systemd not asked


def test_with_no_service_there_is_none_to_bring_up_to_date(root: Path, systemd: tuple) -> None:
    env, service, asked = systemd
    subprocess.run([root / "current" / "service.sh", "refresh", str(root), "friday"], env=env, check=True)
    assert not service.exists() and not asked.exists()


def test_run_sh_brings_it_up_to_date_then_starts_the_server(root: Path, systemd: tuple) -> None:
    env, service, asked = systemd
    service.write_text(OLD_UNIT.format(root=root))
    here = root / "versions" / "0.7.7"
    (here / "run.sh").write_bytes((LINUX / "run.sh").read_bytes())
    (here / "app.env").write_text("FRIDAY_APP_VERSION=0.7.7\n")
    (here / "friday" / "python" / "bin" / "python3.12").write_text('#!/bin/sh\necho "$@" > "$FRIDAY_APP_PATH/served"\n')
    subprocess.run([root / "start.sh"], env=env, check=True, timeout=30)
    assert (root / "served").read_text().split() == ["-P", "-m", "friday.server.main", "serve"]
    assert service.read_text() == unit(root) and asked.read_text().splitlines() == ["--user daemon-reload"]
