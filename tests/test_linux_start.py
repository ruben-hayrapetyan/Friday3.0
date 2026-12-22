"""Friday for Linux's own scripts (H251–H254), run for real on a stand-in Friday: Linux/start.sh, which puts
a waiting version in and the one before back when a new one doesn't come up, and Linux/setup.sh with no systemd
(FRIDAY_NO_SYSTEMD=1: the files only; the service is tests/linux/'s, in containers). GNU coreutils' `mv -T` is in
both, so they run on Linux only: on debian, through remote-run, and on GitHub's Linux machines."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from friday.core import linux_app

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
    assert (root / "served").read_text().split() == ["-m", "friday.server.main", "serve"]
    assert service.read_text() == unit(root) and asked.read_text().splitlines() == ["--user daemon-reload"]
