"""Friday for Linux's own scripts (H251–H254), run for real on a stand-in Friday: Linux/start.sh, which puts
a waiting version in and the one before back when a new one doesn't come up, and Linux/setup.sh with no systemd
(FRIDAY_NO_SYSTEMD=1: the files only; the service is tests/linux/'s, in containers). GNU coreutils' `mv -T` is in
both, so they run on Linux only: on debian, through remote-run, and on GitHub's Linux machines."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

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
    for script in ("start.sh", "friday-open", "uninstall.sh", "setup.sh"):
        (folder / script).write_bytes((LINUX / script).read_bytes())
        (folder / script).chmod(0o755)
    (folder / "friday.png").write_bytes(b"png")
    return folder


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


def test_a_new_version_that_doesnt_come_up_twice_is_put_back(root: Path) -> None:
    """The server clears `trying` once it answers (server/linux_app.py started); here it never does."""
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


# setup.sh, the files only


UNIT = f"friday-test-{os.getpid()}"  # never the person's own Friday's name, on a machine that has one


def setup(folder: Path, root: Path, home: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "HOME": str(home), "FRIDAY_APP_ROOT": str(root), "FRIDAY_NO_SYSTEMD": "1",
           "XDG_DATA_HOME": str(home / ".local" / "share"), "FRIDAY_UNIT": UNIT}  # fmt: skip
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


def test_setup_clears_what_an_earlier_friday_left_waiting(tmp_path: Path) -> None:
    home, root = tmp_path / "home", tmp_path / "app" / "friday-app"
    root.mkdir(parents=True)
    for leftover in ("trying", "pending", "failed"):
        (root / leftover).write_text("x\n")
    assert setup(stand_in(tmp_path / "u" / "friday-0.7.7", "0.7.7"), root, home).returncode == 0
    assert not any((root / leftover).exists() for leftover in ("trying", "pending", "failed"))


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
