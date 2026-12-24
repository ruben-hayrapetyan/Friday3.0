"""Opening Friday for Linux (22 Dec, approved: UI/linux-app), its scripts run for real beside stand-ins for the window,
systemd and the browser: Linux/friday-open picks its own window or the browser, Linux/allow-window.sh gets the window
its sandbox, Linux/service.sh keeps the app menu's entry."""

import contextlib
import http.server
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from friday.core.db import connect
from friday.planner.store import load_settings
from friday.server.main import initialize

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Friday for Linux's scripts run on Linux")
LINUX = Path(__file__).resolve().parents[1] / "Linux"


class Computer:
    """A person's Linux: Friday's folder, what's on their PATH, and what each of those was run with."""

    def __init__(self, folder: Path) -> None:
        self.home = folder / "home"
        self.root = self.home / ".local/share/friday-app"
        self.bin = folder / "bin"
        self.said = folder / "ran.txt"
        self.proc = folder / "proc"
        self.apparmor = folder / "apparmor.d"
        version = self.root / "versions/9"
        for made in (
            self.bin,
            version / "window",
            version / "friday/python/bin",
            self.apparmor,
            self.proc / "sys/kernel",
        ):
            made.mkdir(parents=True)
        (self.root / "current").symlink_to("versions/9")
        for script in ("friday-open", "allow-window.sh", "service.sh", "start.sh", "uninstall.sh"):
            self.script(version / script, (LINUX / script).read_text(), whole=True)
        self.script(self.root / "friday-open", (LINUX / "friday-open").read_text(), whole=True)
        (version / "friday.png").write_bytes(b"the icon")
        self.up = folder / "up"  # Friday answers while this is here
        self.script(version / "friday/python/bin/python3.12", f'case "$2" in status) [ -e {self.up} ] && echo 7 ;; '
                    f'taken) [ -e {folder}/taken ] ;; ready) true ;; '
                    f'link) cat {folder}/link; [ ! -e {folder}/refused ] ;; esac')  # fmt: skip
        self.link = folder / "link"  # what Friday's Python says of a friday:// link (tests/test_linux_port.py)
        self.script(self.bin / "systemctl", f'touch "{self.up}"')
        for name in ("xdg-open", "notify-send", "update-desktop-database"):
            self.script(self.bin / name, "")
        self.window()

    def script(self, path: Path, body: str, whole: bool = False) -> None:
        path.write_text(body if whole else f'#!/bin/bash\necho "$(basename "$0") $*" >> "{self.said}"\n{body}\n')
        path.chmod(0o755)

    def window(self, body: str = "") -> None:
        self.script(self.root / "versions/9/window/friday-window", body)

    def env(self, **more: str) -> dict[str, str]:
        ours = {"HOME": str(self.home), "PATH": f"{self.bin}:/usr/bin:/bin", "DISPLAY": ":99",
                "FRIDAY_UNIT": "friday-t", "FRIDAY_PATIENCE": "2",
                "FRIDAY_PROC": str(self.proc), "FRIDAY_APPARMOR": str(self.apparmor),
                "XDG_CONFIG_HOME": str(self.home / ".config"),
                "XDG_DATA_HOME": str(self.home / ".local/share")}  # fmt: skip
        return {**ours, **more}

    def run(self, *command: object, **more: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [str(c) for c in command], env=self.env(**more), capture_output=True, text=True, timeout=30
        )

    def open(self, *args: str, **more: str) -> list[str]:
        """What opening Friday ran, but for its asking whether Friday answers."""
        self.said.write_text("")
        self.last = self.run(self.root / "friday-open", *args, **more)
        return [line.rstrip() for line in self.said.read_text().splitlines() if not line.startswith("python3.12")]

    def kernel(self, name: str, value: str) -> None:
        (self.proc / "sys" / name).parent.mkdir(parents=True, exist_ok=True)
        (self.proc / "sys" / name).write_text(f"{value}\n")


@pytest.fixture
def computer(tmp_path: Path) -> Computer:
    return Computer(tmp_path)


def test_opens_its_own_window_and_leaves_starting_friday_to_it(computer: Computer) -> None:
    assert computer.open() == ["friday-window"]
    assert computer.open("inbox") == ["friday-window --page=inbox inbox"]
    assert computer.open("--hidden") == ["friday-window --hidden"]
    assert computer.open("friday://add?text=Tom & Jerry 2h") == ["friday-window friday://add?text=Tom & Jerry 2h"]


BROWSER = ["systemctl --user start friday-t.service", "xdg-open http://127.0.0.1:8765/"]


def test_the_browser_where_there_is_no_window_to_show(computer: Computer) -> None:
    assert computer.open(DISPLAY="") == BROWSER
    assert computer.open("inbox", DISPLAY="") == ["xdg-open http://127.0.0.1:8765/#/inbox"]
    assert computer.open("plan", DISPLAY="") == ["xdg-open http://127.0.0.1:8765/#/"]
    assert computer.open("--browser", "settings") == ["xdg-open http://127.0.0.1:8765/#/settings"]
    assert computer.open("--hidden", DISPLAY="") == [], "at login: no browser tab nobody asked for"
    (computer.root / "versions/9/window/friday-window").unlink()
    assert computer.open() == ["xdg-open http://127.0.0.1:8765/"]


def test_a_window_that_falls_over_at_once_is_the_browser_instead(computer: Computer) -> None:
    computer.window("exit 133")  # Chrome's end where its sandbox isn't allowed
    assert computer.open() == ["friday-window", *BROWSER]
    computer.window("exit 0")
    assert computer.open() == ["friday-window"], "closed, or handed to the one already open"


def test_a_library_missing_is_the_browser(computer: Computer) -> None:
    computer.script(computer.bin / "ldd", 'echo "	libgtk-3.so.0 => not found"')
    assert [ran for ran in computer.open() if not ran.startswith("ldd")] == BROWSER


def test_serve_starts_friday_and_says_why_it_cant(computer: Computer) -> None:
    assert computer.open("--serve") == ["systemctl --user start friday-t.service"] and computer.last.returncode == 0
    assert computer.open("--serve") == [] and computer.last.returncode == 0
    computer.up.unlink()
    computer.script(computer.bin / "systemctl", "")  # started, and never answering
    start = "systemctl --user start friday-t.service"
    assert computer.open("--serve") == [start] and computer.last.returncode == 1
    assert "Friday didn't start" in computer.last.stderr and "journalctl --user -u friday-t" in computer.last.stderr
    (computer.up.parent / "taken").touch()
    assert computer.open("--serve") == [start], "beside another program Friday is started, and moves (ask.py port)"
    why = "Another program is using Friday's port (8765), so Friday can't start."
    assert computer.last.stderr.strip() == why and computer.last.returncode == 1
    assert computer.open(DISPLAY="") == [start, f"notify-send -a Friday Friday {why}"]


def test_a_new_version_that_hangs_is_put_back_by_opening_friday(computer: Computer) -> None:
    """22 Dec, the review: one that starts and never answers doesn't end, so nothing started it again and start.sh never
    came to put the one before back: opening Friday said it didn't start, each time, until the computer restarted."""
    start, again = (f"systemctl --user {how} friday-t.service" for how in ("start", "restart"))
    trying = computer.root / "trying"
    trying.write_text("1\n")
    # as start.sh: the third start puts the one before back, which answers
    computer.script(computer.bin / "systemctl", f'n=$(cat "{trying}"); echo $((n + 1)) > "{trying}"; '
                    f'[ "$n" -lt 3 ] || {{ rm "{trying}"; touch "{computer.up}"; }}')  # fmt: skip
    assert computer.open("--serve") == [start, again, again] and computer.last.returncode == 0
    computer.up.unlink()
    computer.script(computer.bin / "systemctl", "")
    trying.write_text("1\n")  # with none to put back it never ends: said, not tried for ever
    assert computer.open("--serve") == [start, again, again] and computer.last.returncode == 1
    trying.unlink()
    assert computer.open("--serve") == [start], "one that has answered before is left to get there"


def test_friday_is_waited_for_by_the_clock(computer: Computer) -> None:
    """23 Dec, the audit: counted in tries, a version that hangs once it's asked (two seconds a try) was waited for
    five times as long, past the window's ten minutes, which ended this before the one before was put back."""
    python = computer.root / "versions/9/friday/python/bin/python3.12"
    computer.script(python, 'case "$2" in status) sleep 2 ;; taken) false ;; esac')
    computer.script(computer.bin / "systemctl", "")
    began = time.monotonic()
    assert computer.open("--serve", FRIDAY_PATIENCE="4") and computer.last.returncode == 1
    assert 4 <= time.monotonic() - began < 9.5  # asked first (2 s), then 4 s and the try under way


def test_your_own_python_settings_never_reach_fridays(computer: Computer) -> None:
    """23 Dec, the second audit: with PYTHONHOME set, opening Friday never heard it answer; with pip packages of your
    own its first setup took those."""
    seen = computer.root / "seen"
    python = computer.root / "versions/9/friday/python/bin/python3.12"
    computer.script(python, f'env | grep "^PYTHON" | sort | tr "\\n" " " >> "{seen}"; echo >> "{seen}"; '
                    'case "$2" in status) echo 7 ;; ready) exit 4 ;; esac')  # fmt: skip
    computer.open("--serve", PYTHONPATH="/home/ana/code", PYTHONHOME="/home/ana/python")
    assert "python3.12 -P -m friday.server.main init" in computer.said.read_text()
    assert {line.strip() for line in seen.read_text().splitlines()} == {"PYTHONNOUSERSITE=1"}


INIT = "python3.12 -P -m friday.server.main init --if-new --bedtime 23:30 --wake 07:30"


@pytest.mark.parametrize(("ended", "sets_up"), [(0, False), (4, True), (1, False), (2, False), (124, False)])
def test_friday_is_set_up_only_once_it_says_it_isnt(computer: Computer, ended: int, sets_up: bool) -> None:
    """23 Dec, the audit: opened on a busy computer, a Friday that didn't answer in two seconds was taken for one never
    set up: its person's sleep became 11:30pm to 7:30am and their time zone the computer's (Linux/ask.py `ready`)."""
    python = computer.root / "versions/9/friday/python/bin/python3.12"
    computer.script(python, f'case "$2" in status) echo 7 ;; ready) exit {ended} ;; esac')
    computer.open("--serve")
    assert computer.last.returncode == 0
    assert [ran for ran in computer.said.read_text().splitlines() if " init " in ran] == ([INIT] if sets_up else [])


class Busy(http.server.BaseHTTPRequestHandler):
    """A Friday that answers its first question at once and the next in 2.5 s, as one that has just started planning."""

    ready = True
    asked: list[str]

    def do_GET(self) -> None:
        self.asked.append(self.path)
        time.sleep(2.5 if len(self.asked) > 1 else 0)
        self.send_response(200)
        self.end_headers()
        with contextlib.suppress(OSError):
            self.wfile.write(json.dumps({"server_pid": 7, "ready": self.ready}).encode())

    def log_message(self, *_: object) -> None:
        pass


@pytest.mark.parametrize("says", [True, False])
@pytest.mark.parametrize("yours", [True, False])
def test_what_you_chose_outlives_a_busy_start(computer: Computer, tmp_path: Path, yours: bool, says: bool) -> None:
    """The same, with the real ask.py, `init` and database: the audit's own steps. Even a Friday that says it isn't set
    up, of a database that is, changes nothing you chose; one with nothing yet gets the first start's."""
    python = computer.root / "versions/9/friday/python/bin/python3.12"
    python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    (computer.root / "versions/9/ask.py").write_bytes((LINUX / "ask.py").read_bytes())
    data = tmp_path / "data"
    data.mkdir()
    if yours:
        initialize(data / "friday.db", "Europe/Paris", "01:30", "09:30", 60)
    kind = type("Its", (Busy,), {"asked": [], "ready": says})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), kind)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        port = str(server.server_address[1])
        computer.open("--serve", FRIDAY_PORT=port, FRIDAY_DATA_DIR=str(data), TZ="America/New_York")
    finally:
        server.shutdown()
    assert computer.last.returncode == 0 and len(kind.asked) == 2, computer.last.stderr
    if not yours and says:
        assert not (data / "friday.db").exists()
        return
    kept = load_settings(connect(data / "friday.db"))
    assert kept["time"].timezone == ("Europe/Paris" if yours else "America/New_York")
    nights = {(day.bedtime, day.wake) for day in kept["sleep"].values()}
    assert nights == {("01:30", "09:30") if yours else ("23:30", "07:30")}


PACKAGES = {  # the package's version, the one that runs here, the package's last put in here; whether it goes in
    "a newer package": ("0.9.3.1", "0.9.2.1", "0.9.2.1", True),
    "from before it was written down": ("0.9.3.1", "0.9.2.1", None, True),
    "the package's own": ("0.9.3.1", "0.9.3.1", "0.9.3.1", False),
    "updated past it": ("0.9.3.1", "0.9.4.1", "0.9.3.1", False),
    "updated past a newer package": ("0.9.3.1", "0.9.5.1", "0.9.2.1", False),
    "no longer a test user, with everyone's lower number": ("0.9.2.1", "0.8.4.0", "0.9.2.1", False),
    "no longer a test user, then a newer package": ("0.9.4.1", "0.8.4.0", "0.9.2.1", True),
}


@pytest.mark.parametrize(("package", "here", "put_in", "goes_in"), PACKAGES.values(), ids=PACKAGES)
def test_a_package_goes_in_once(computer: Computer, package: str, here: str, put_in: str | None, goes_in: bool) -> None:
    """23 Dec, the audit: someone who left the test users for everyone's version, whose number is lower, was given the
    package's test version back at every opening."""
    opt = computer.home / "opt"
    opt.mkdir()
    (opt / "VERSION").write_text(f"{package}\n")
    computer.script(opt / "open", "")
    (computer.root / "current/VERSION").write_text(f"{here}\n")
    if put_in:
        (computer.root / "package-version").write_text(f"{put_in}\n")
    said = computer.open("inbox", FRIDAY_PACKAGE=str(opt))
    assert said == (["open inbox"] if goes_in else ["friday-window --page=inbox inbox"])


def in_package(computer: Computer, version: str) -> dict[str, str]:
    opt = computer.home / "opt"
    opt.mkdir(exist_ok=True)
    (opt / "VERSION").write_text(f"{version}\n")
    computer.script(opt / "open", "")
    return {"FRIDAY_PACKAGE": str(opt)}


LEFT = {  # the package's version, the one here as Friday was opened with it installed, the package's put in before
    "the install line's own version": ("0.9.3.1", "0.9.3.1", None),
    "one Friday had updated itself past": ("0.9.4.1", "0.9.5.1", "0.9.3.1"),
    "from before it was written down": ("0.9.3.1", "0.9.4.1", None),
}


@pytest.mark.parametrize(("package", "here", "put_in"), LEFT.values(), ids=LEFT)
def test_a_package_that_wasnt_needed_doesnt_come_back_either(
    computer: Computer, package: str, here: str, put_in: str | None
) -> None:
    """24 Dec, the audit: only a package that was put in was written down, so one there and not needed put the test
    version back over everyone's, once, for someone who had left the test users."""
    env, current = in_package(computer, package), computer.root / "current/VERSION"
    if put_in:
        (computer.root / "package-version").write_text(f"{put_in}\n")
    current.write_text(f"{here}\n")
    assert computer.open(**env) == ["friday-window"]
    current.write_text("0.8.4.0\n")  # left the test users
    assert computer.open(**env) == ["friday-window"]
    env = in_package(computer, "0.9.9.1")
    assert computer.open("inbox", **env) == ["open inbox"], "a newer one you install since is one you want"


def test_a_friday_that_isnt_from_a_package_says_nothing_of_one(computer: Computer) -> None:
    (computer.root / "current/VERSION").write_text("0.9.3.1\n")
    assert computer.open(FRIDAY_PACKAGE=str(computer.home / "none")) == ["friday-window"]
    assert not (computer.root / "package-version").exists() and computer.last.stderr == ""


def test_the_wait_for_friday_ends_with_all_it_started(computer: Computer) -> None:
    """24 Dec, the audit: quit while a new version was still starting, Friday started itself again minutes later: the
    window's Quit now ends this (Linux/window/run.js), as here, with what it's waiting on."""
    (computer.root / "trying").write_text("1\n")
    computer.script(computer.bin / "systemctl", "")  # started, and never answering
    computer.said.write_text("")
    waiting = subprocess.Popen(
        [computer.root / "friday-open", "--serve"], env=computer.env(), start_new_session=True, stderr=subprocess.PIPE
    )
    until = time.monotonic() + 10
    while "systemctl" not in computer.said.read_text() and time.monotonic() < until:
        time.sleep(0.05)
    os.killpg(waiting.pid, signal.SIGTERM)
    waiting.communicate(timeout=5)  # and nothing is left holding what it says
    began = computer.said.read_text()
    assert began.count("systemctl") == 1
    time.sleep(3)  # past its patience: it would have started Friday again by now
    assert computer.said.read_text() == began


def test_everything_goes_to_the_port_friday_has(computer: Computer) -> None:
    """Moved from 8765 when it started: another person's Friday or another program had it (22 Dec, the review)."""
    computer.script(computer.bin / "systemctl", f'touch "{computer.up}"; echo 8767 > "{computer.root}/port"')
    assert computer.open(DISPLAY="") == [BROWSER[0], "xdg-open http://127.0.0.1:8767/"]
    assert "python3.12" in computer.said.read_text() and "status 8767" in computer.said.read_text()
    assert computer.open("todo", DISPLAY="") == ["xdg-open http://127.0.0.1:8767/#/todo"]
    for bad in ("", "x y", "87 67"):
        (computer.root / "port").write_text(bad)
        assert computer.open(DISPLAY="") == ["xdg-open http://127.0.0.1:8765/"], bad
    assert computer.open(DISPLAY="", FRIDAY_PORT="9100") == ["xdg-open http://127.0.0.1:9100/"]


def test_a_link_without_a_window_is_still_done(computer: Computer) -> None:
    computer.link.write_text("-\n")
    assert computer.open("friday://add?text=essay 3h", DISPLAY="") == [BROWSER[0]], "added; no page nobody asked for"
    assert "link 8765 friday://add?text=essay 3h" in computer.said.read_text()
    computer.link.write_text("/settings/updates\n")
    assert computer.open("friday://join?invite=x", DISPLAY="") == ["xdg-open http://127.0.0.1:8765/#/settings/updates"]
    computer.link.write_text("“essay” wasn't added: Friday didn't answer.\n")
    (computer.up.parent / "refused").touch()
    said = computer.open("friday://add?text=essay", DISPLAY="")
    assert said == ["notify-send -a Friday Friday “essay” wasn't added: Friday didn't answer."]
    assert computer.last.returncode == 1


@pytest.mark.parametrize(
    ("kernel", "allowed"),
    [
        ({}, True),
        ({"kernel/unprivileged_userns_clone": "1", "user/max_user_namespaces": "127000"}, True),
        ({"kernel/unprivileged_userns_clone": "0"}, False),
        ({"user/max_user_namespaces": "0"}, False),
        ({"kernel/apparmor_restrict_unprivileged_userns": "0"}, True),
        ({"kernel/apparmor_restrict_unprivileged_userns": "1"}, False),
    ],
)
def test_the_window_only_where_chrome_can_have_its_sandbox(computer: Computer, kernel: dict, allowed: bool) -> None:
    for name, value in kernel.items():
        computer.kernel(name, value)
    assert (computer.run(LINUX / "allow-window.sh", "--allowed").returncode == 0) is allowed
    assert computer.open() == (["friday-window"] if allowed else BROWSER)


def test_ubuntu_is_asked_once_for_the_window(computer: Computer) -> None:
    computer.kernel("kernel/apparmor_restrict_unprivileged_userns", "1")
    computer.script(computer.bin / "sudo", 'while [ "$1" = -p ]; do shift 2; done; "$@"')
    computer.script(computer.bin / "apparmor_parser", "")
    said = computer.run(LINUX / "allow-window.sh")
    assert said.returncode == 0, said.stderr
    profile = (computer.apparmor / "friday-window").read_text()
    assert "userns," in profile and "/.local/share/friday-app/versions/*/window/friday-window" in profile
    assert f"apparmor_parser -r {computer.apparmor}/friday-window" in computer.said.read_text()
    assert computer.open() == ["friday-window"]
    computer.said.write_text("")
    assert computer.run(LINUX / "allow-window.sh").returncode == 0 and "sudo" not in computer.said.read_text()


def test_refused_or_without_sudo_its_the_browser_and_it_says_how_later(computer: Computer) -> None:
    computer.kernel("kernel/apparmor_restrict_unprivileged_userns", "1")
    computer.script(computer.bin / "sudo", "exit 1")
    said = computer.run(LINUX / "allow-window.sh")
    assert said.returncode == 1 and "allow-window.sh" in said.stderr and "browser" in said.stderr
    assert not (computer.apparmor / "friday-window").exists()
    assert computer.open() == BROWSER


def test_the_sandbox_is_never_turned_off() -> None:
    """Without it a page could reach the person's files: the window isn't shown instead (allow-window.sh)."""
    for file in [*LINUX.glob("*.sh"), LINUX / "friday-open", *LINUX.glob("window/*.*js")]:
        code = "\n".join(line for line in file.read_text().splitlines() if not re.match(r"\s*(#|//)", line))
        assert not re.search(r"no-sandbox|disable-setuid-sandbox|sandbox: false", code), file


def test_the_app_menus_entry_takes_fridays_links_and_is_kept_up_to_date(computer: Computer) -> None:
    entry = computer.home / ".local/share/applications/friday-t.desktop"
    service = computer.root / "current/service.sh"
    assert computer.run(service, "menu", computer.root, "friday-t").returncode == 0
    lines = entry.read_text().splitlines()
    assert f'Exec="{computer.root}/friday-open" %u' in lines and f"Icon={computer.root}/friday.png" in lines
    assert "MimeType=x-scheme-handler/friday;" in lines and "StartupWMClass=friday-t" in lines
    assert (computer.root / "friday.png").read_bytes() == b"the icon"

    # one installed before the window: the browser's entry, the placeholder icon
    entry.write_text(f'[Desktop Entry]\nType=Application\nName=Friday\nExec="{computer.root}/friday-open"\n')
    (computer.root / "friday.png").write_bytes(b"October's placeholder")
    assert computer.run(service, "refresh", computer.root, "friday-t").returncode == 0
    assert entry.read_text().splitlines() == lines and (computer.root / "friday.png").read_bytes() == b"the icon"

    computer.said.write_text("")
    computer.run(service, "refresh", computer.root, "friday-t")
    assert "update-desktop-database" not in computer.said.read_text(), "up to date: nothing written"
    entry.unlink()
    computer.run(service, "refresh", computer.root, "friday-t")
    assert not entry.exists(), "taken out of the menu by its person: it stays out"


@pytest.mark.parametrize("deaf", [False, True])
def test_uninstalling_closes_the_window_itself_and_waits_for_it(computer: Computer, deaf: bool) -> None:
    """Its helpers are programs of the same name (22 Dec, on openSUSE: all signaled at once, the helpers went first
    and the window fell over, there still as Friday's files went). One that won't close is ended all the same."""
    program = computer.root / "versions/9/window/friday-window"
    other = computer.home / "other/friday-app/versions/9/window/friday-window"  # another Friday's: left alone
    other.parent.mkdir(parents=True)
    (computer.root / "uninstall.sh").write_bytes((LINUX / "uninstall.sh").read_bytes())
    (computer.root / "uninstall.sh").chmod(0o755)
    said = computer.home / "signals"
    said.write_text("")
    body = (
        'trap \'[ "$1" = deaf ] || { sleep 0.5; echo "$1" >> "$0"; exit 0; }\' TERM; echo up; '
        "while true; do sleep 0.05; done"
    )
    kinds = [
        (program, "deaf" if deaf else "window", ""),
        (program, "helper", "--type=gpu-process"),
        (other, "other", ""),
    ]
    began = [
        subprocess.Popen([path, "-c", body, said, name, *([kind] if kind else [])], executable="/bin/bash",
                         stdout=subprocess.PIPE)
        for path, name, kind in kinds
    ]  # fmt: skip
    try:
        for one in began:
            assert one.stdout is not None and one.stdout.readline() == b"up\n"
        ran = computer.run(computer.root / "uninstall.sh", FRIDAY_PATIENCE="1" if deaf else "10")
        assert ran.returncode == 0, ran.stderr
        window, helper, others = began
        assert window.wait(5) == (-9 if deaf else 0) and others.poll() is None
        assert helper.wait(5) == -9, "ended by itself with its window, or after it"
        assert said.read_text().split() == ([] if deaf else ["window"]), (
            "the helper was asked, as if it were the window"
        )
        assert not computer.root.exists()
    finally:
        for one in began:
            one.kill()
            one.wait()


def test_uninstalling_takes_the_windows_things_too_and_only_those(computer: Computer) -> None:
    config = computer.home / ".config"
    (config / "autostart").mkdir(parents=True)
    (config / "autostart/friday-t-window.desktop").touch()
    (config / "autostart/other.desktop").touch()
    for kept in ("friday-t-window", "friday"):
        (config / kept).mkdir()
        (config / kept / "x").touch()
    said = computer.run(computer.root / "current/uninstall.sh")
    assert said.returncode == 1, "run from a version's folder, not Friday's own: refused"
    (computer.root / "uninstall.sh").write_bytes((LINUX / "uninstall.sh").read_bytes())
    (computer.root / "uninstall.sh").chmod(0o755)
    said = computer.run(computer.root / "uninstall.sh")
    assert said.returncode == 0, said.stderr
    assert not computer.root.exists() and not (config / "friday-t-window").exists()
    assert (
        sorted(p.name for p in (config / "autostart").iterdir()) == ["other.desktop"] and (config / "friday/x").exists()
    )
