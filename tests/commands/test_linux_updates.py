"""Friday for Linux's updater (H251–H254; commands/updates.py, sync/updates.py, core/linux_app.py), black
box through its commands, with a stand-in site serving a real .tar.gz of a stand-in Friday. The Mac app's updater
is held unchanged here too: what's offered, what's downloaded and how it names itself, without FRIDAY_APP_HOST.
Linux/start.sh's half (putting a waiting version in, putting the one before back) is tests/test_linux_start.py's."""

import errno
import hashlib
import io
import json
import os
import tarfile
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from email.message import Message
from pathlib import Path

import pytest

from friday.commands import connecting, updates
from friday.core import linux_app
from friday.core.time import parse_local, to_utc
from friday.server.jobs import look_for_updates
from friday.sync import updates as net
from tests.commands.helpers import TZ, App, new_app
from tests.commands.test_updates import finish

FEED = "https://site.example/updates.json"
IMAGE = b"Friday's disk image"
RESTART = linux_app.restart


def friday_tar(version: str, *, top: str | None = None, extra: dict[str, bytes] | None = None,
               links: dict[str, str] | None = None, leave_out: tuple[str, ...] = ()) -> bytes:  # fmt: skip
    """A stand-in Friday for Linux as Linux/build.sh packs it: friday-VERSION/ with its VERSION, run.sh and Python."""
    top = top or f"friday-{version}"
    files = {f"{top}/VERSION": f"{version}\n".encode(), f"{top}/run.sh": b"#!/bin/sh\n",
             f"{top}/friday/python/bin/python3.12": b"#!/bin/sh\n"}  # fmt: skip
    files = {k: v for k, v in files.items() if not k.endswith(leave_out)} | (extra or {})
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as packed:
        for name, body in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(body), 0o755
            packed.addfile(info, io.BytesIO(body))
        for name, target in (links or {}).items():
            info = tarfile.TarInfo(name)
            info.type, info.linkname = tarfile.SYMTYPE, target
            packed.addfile(info)
    return out.getvalue()


def entry(number: str, linux: bytes | None) -> dict:
    found = {"version": number, "released": "2026-12-06", "url": f"https://site.example/downloads/Friday-{number}.dmg",
             "sha256": hashlib.sha256(IMAGE).hexdigest(), "bytes": len(IMAGE),
             "notes": {"summary": f"{number}.", "new": [], "changed": [], "fixed": []}}  # fmt: skip
    if linux is not None:
        found["linux"] = {"url": f"https://site.example/test/Friday-{number}-linux-x86_64.tar.gz",
                          "sha256": hashlib.sha256(linux).hexdigest(), "bytes": len(linux)}  # fmt: skip
    return found


class Site:
    """The feed a test user's Friday reads, and its downloads; what each request said it was."""

    def __init__(self) -> None:
        self.tars = {"0.7.9": friday_tar("0.7.9"), "0.7.8": friday_tar("0.7.8")}
        self.versions = [entry("0.8.0", None), entry("0.7.9", self.tars["0.7.9"]), entry("0.7.8", self.tars["0.7.8"])]
        self.agents: list[str] = []
        self.asked: list[str] = []
        self.removed = False  # in the hub: the code is nobody's

    def __call__(self, request: urllib.request.Request, timeout: int) -> io.BytesIO:
        self.agents.append(request.get_header("User-agent"))
        url = request.full_url
        self.asked.append(url)
        if url == FEED:  # with a test user's code, theirs too, and whose code it is
            mine = request.get_header("X-friday-test-user") is not None and not self.removed
            feed = {"versions": [v for v in self.versions if mine or not v.get("test")]}
            feed |= {"current": feed["versions"][0]["version"]} | ({"test_user": "Ana"} if mine else {})
            return io.BytesIO(json.dumps(feed).encode())
        if url.endswith("/test/swap"):  # a site from before invites: the code stays a code
            raise urllib.error.HTTPError(url, 404, "none", Message(), io.BytesIO(b"{}"))
        for number, body in self.tars.items():
            if url.endswith(f"Friday-{number}-linux-x86_64.tar.gz"):
                return io.BytesIO(body)
        return io.BytesIO(IMAGE)


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> Iterator[Site]:
    serving = Site()
    monkeypatch.setattr("urllib.request.urlopen", serving)
    monkeypatch.setenv("FRIDAY_UPDATE_FEED", FEED)
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.7.7")
    updates.RUNS.clear()
    yield serving
    updates.RUNS.clear()


@pytest.fixture
def root(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Friday's folder as setup.sh leaves it, 0.7.7 current; the server told it's Friday for Linux (run.sh)."""
    folder = tmp_path / "friday-app"
    (folder / "versions" / "0.7.7").mkdir(parents=True)
    (folder / "current").symlink_to("versions/0.7.7")
    monkeypatch.setenv("FRIDAY_APP_HOST", "linux")
    monkeypatch.setenv("FRIDAY_APP_PATH", str(folder))
    monkeypatch.setenv("FRIDAY_UPDATE_DIR", str(folder / "updates"))
    # a downloaded version goes in by itself: only a test of that (`stops`) has the server ask to be started again
    monkeypatch.setattr(linux_app, "restart", lambda: None)
    monkeypatch.setattr(linux_app, "restarting", None, raising=False)
    return folder


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


class Hub:
    def publish(self, *a: object, **k: object) -> None:
        pass


def launch(app: App) -> dict:
    updates.RUNS.clear()
    look_for_updates(app.conn, app.now_utc, {}, Hub(), None, Path("."), 1)
    return app.do("update_status")


def downloaded(app: App) -> dict:
    app.do("update_start")
    run = updates.run_for(app.conn)
    if run.thread is not None:
        run.thread.join(10)
    return app.do("update_status")


@pytest.fixture
def stops(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The server shutting itself down to be started again (linux_app.restart), recorded instead of done; and any
    signal it would send itself, which it mustn't: a Friday ended by a signal stays stopped (7 Dec)."""
    done: list[str] = []
    monkeypatch.setattr(linux_app, "stopping", lambda: done.append("shut down"))
    monkeypatch.setattr(linux_app, "restart", RESTART)
    monkeypatch.setattr(linux_app, "restart_asked", False)
    monkeypatch.setattr(os, "kill", lambda pid, sig: done.append(f"signal {sig}"))

    class Now(threading.Timer):  # no waiting in a test
        def start(self) -> None:
            self.function(*self.args)

    monkeypatch.setattr(linux_app.threading, "Timer", lambda delay, function, args=(): Now(delay, function, args))
    return done


# What's offered and how it asks


def test_linux_is_offered_only_versions_with_a_linux_download(app: App, site: Site, root: Path) -> None:
    shown = launch(app)
    assert [v["version"] for v in shown["versions"]] == ["0.7.9", "0.7.8"]  # not 0.8.0: no Linux build of it
    assert all(agent == "Friday/0.7.7 (Linux)" for agent in site.agents)


def test_the_mac_is_offered_every_newer_version_as_before(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("FRIDAY_APP_HOST", raising=False)
    shown = launch(app)
    assert [v["version"] for v in shown["versions"]] == ["0.8.0", "0.7.9", "0.7.8"]
    assert set(site.agents) == {"Friday/0.7.7 (Mac)"}
    assert app.do("status")["host"] is None


def test_status_says_its_friday_for_linux(app: App, root: Path) -> None:
    assert app.do("status")["host"] == "linux"


def test_a_version_just_put_back_isnt_offered_until_the_next_look_either(app: App, site: Site, root: Path) -> None:
    """22 Dec, the review: found before it was put in, it stood in the list, its window popping up, until then."""
    assert launch(app)["versions"][0]["version"] == "0.7.9"
    (root / "failed").write_text("0.7.9\n")
    shown = app.do("update_status")
    assert [v["version"] for v in shown["versions"]] == ["0.7.8"]
    (root / "failed").write_text("0.7.8\n")
    assert [v["version"] for v in app.do("update_status")["versions"]] == ["0.7.9"]


def test_a_version_put_back_isnt_offered_again_and_settings_says_so(app: App, site: Site, root: Path) -> None:
    """6 Dec, in a systemd container: put back, then a look for updates cleared what Settings said."""
    (root / "failed").write_text("0.7.9\n")
    said = (
        "Friday 0.7.9 didn't start on this computer, so Friday 0.7.7 is back. It won't be offered here again. "
        "Your data couldn't be put back as it was before that update, so what that version changed stays."
    )
    shown = launch(app)
    assert [v["version"] for v in shown["versions"]] == ["0.7.8"] and shown["message"] == said
    app.do("update_check")
    updates.run_for(app.conn).thread.join(10)
    assert app.do("update_status")["message"] == said


def put_back_with_your_data(app: App, root: Path, version: str = "0.7.9", at: str = "2026-12-24T15:12") -> Path:
    """As start.sh leaves it: the version before back, and the data from just before the update."""
    folder = connecting.data_file(app.conn).parent
    (root / "failed").write_text("0.7.9\n")
    (folder / "put-back" / "newer").mkdir(parents=True)
    made = to_utc(parse_local(at), TZ) * 60
    (folder / "put-back" / "note").write_text(json.dumps({"version": version, "made": made}))
    return folder


@pytest.mark.parametrize(
    ("clock", "at"), [("12h", "3:12pm on December 24"), ("24h", "15:12 on December 24")], ids=["12h", "24h"]
)
def test_your_data_put_back_too_says_what_is_lost(app: App, site: Site, root: Path, clock: str, at: str) -> None:
    """24 Dec, the user's answer: what they did in between is lost, and they're told so plainly, where they're told the
    update was put back; whatever looks for updates meanwhile."""
    app.do("settings_set", key="clock", value=clock)
    put_back_with_your_data(app, root)
    said = (
        "Friday 0.7.9 didn't start on this computer, so Friday 0.7.7 is back. It won't be offered here again. "
        f"Your data is back too, as it was just before that update ({at}): what you did in Friday after that is lost."
    )
    assert launch(app)["message"] == said
    app.do("update_check")
    updates.run_for(app.conn).thread.join(10)
    assert app.do("update_status")["message"] == said


def test_data_put_back_for_an_update_before_isnt_said_of_this_one(app: App, site: Site, root: Path) -> None:
    put_back_with_your_data(app, root, version="0.7.8")
    assert "Your data couldn't be put back" in app.do("update_status")["message"]


@pytest.mark.parametrize("note", [None, "", "{}", "[]", '{"version": 9, "made": "x"}'])
def test_a_note_that_cant_be_read_says_nothing_untrue(app: App, site: Site, root: Path, note: str | None) -> None:
    folder = put_back_with_your_data(app, root)
    (folder / "put-back" / "note").unlink()
    if note is not None:
        (folder / "put-back" / "note").write_text(note)
    assert "is lost" not in app.do("update_status")["message"]


def test_whats_said_of_a_version_put_back_is_read_from_a_link_too(app: App, site: Site, root: Path) -> None:
    """On a full disk start.sh leaves it as the name a link points at, which takes no room (24 Dec)."""
    (root / "failed").symlink_to("0.7.9")
    assert linux_app.put_back() == "0.7.9"
    assert "Friday 0.7.9 didn't start" in app.do("update_status")["message"]
    linux_app.forget_put_back()
    assert linux_app.put_back() is None and not (root / "failed").is_symlink()


def test_the_hub_sees_a_linux_computer_by_its_name_and_its_linux(root: Path, tmp_path: Path) -> None:
    release = tmp_path / "os-release"
    release.write_text('NAME="Ubuntu"\nPRETTY_NAME="Ubuntu 24.04.1 LTS"\nID=ubuntu\n')
    assert updates.linux_system(release) == "Ubuntu 24.04.1 LTS"
    assert updates.linux_system(tmp_path / "none") is None
    device = updates.this_device()
    assert device["system"] and "macOS" not in device["system"]


# Downloading and unpacking


def test_the_newest_linux_download_is_fetched_checked_and_unpacked_into_updates(app: App, site: Site,
                                                                                root: Path) -> None:  # fmt: skip
    launch(app)
    shown = downloaded(app)
    assert shown["state"] == "ready", shown["message"]
    staged = Path(shown["staged"])
    assert staged == root / "updates" / "0.7.9" / "friday-0.7.9"
    assert (staged / "VERSION").read_text() == "0.7.9\n" and os.access(staged / "run.sh", os.X_OK)
    assert site.asked[-1] == "https://site.example/test/Friday-0.7.9-linux-x86_64.tar.gz"
    assert sorted(p.name for p in (root / "updates" / "0.7.9").iterdir()) == ["friday-0.7.9"]  # the archive let go


def test_later_is_for_the_version_shown_not_the_one_put_back(app: App, site: Site, root: Path) -> None:
    """23 Dec, the second audit: Later was kept for the one that hadn't started, so the popup stayed."""
    launch(app)
    (root / "failed").write_text("0.7.9\n")
    assert app.do("update_status")["popup"] is True
    assert app.do("update_later")["popup"] is False
    assert [v["version"] for v in app.do("update_status")["versions"]] == ["0.7.8"]


def test_the_version_just_put_back_isnt_what_update_fetches(app: App, site: Site, root: Path) -> None:
    """23 Dec, the audit: Settings offered the one before it, and Update downloaded the one that hadn't started."""
    launch(app)
    (root / "failed").write_text("0.7.9\n")
    assert [v["version"] for v in app.do("update_status")["versions"]] == ["0.7.8"]
    shown = downloaded(app)
    assert shown["state"] == "ready", shown["message"]
    assert "/0.7.8/" in shown["staged"] and not (root / "updates" / "0.7.9").exists()


def test_a_download_that_isnt_the_one_published_is_dropped(app: App, site: Site, root: Path) -> None:
    launch(app)
    site.tars["0.7.9"] = friday_tar("0.7.9", extra={"friday-0.7.9/more": b"changed on the way"})
    shown = downloaded(app)
    assert shown["state"] == "failed" and "checksum" in shown["message"]
    assert not list((root / "updates" / "0.7.9").iterdir())


@pytest.mark.parametrize(
    ("packed", "said"),
    [
        (friday_tar("0.7.9", extra={"friday-0.7.9/../../escaped": b"x"}), "something other than Friday"),
        (friday_tar("0.7.9", extra={"/tmp/absolute": b"x"}), "something other than Friday"),
        (friday_tar("0.7.9", extra={"elsewhere/file": b"x"}), "something other than Friday"),
        (friday_tar("0.7.9", links={"friday-0.7.9/out": "/etc"}), "couldn't unpack"),
        (friday_tar("0.7.9", links={"friday-0.7.9/up": "../../.."}), "couldn't unpack"),
        (friday_tar("0.7.9", top="friday-0.7.8"), "something other than Friday"),
        (friday_tar("0.7.9", leave_out=("python3.12",)), "didn't hold this version"),
        (friday_tar("0.7.9", leave_out=("run.sh",)), "didn't hold this version"),
        (friday_tar("0.7.9", extra={"friday-0.7.9/VERSION": b"0.7.8\n"}), "didn't hold this version"),
        (b"not a gzip at all", "couldn't unpack"),
    ],
    ids=[
        "dotdot",
        "absolute",
        "other-folder",
        "link-out",
        "link-up",
        "other-version-folder",
        "no-python",
        "no-run",
        "other-version",
        "not-gzip",
    ],  # fmt: skip
)
def test_nothing_in_a_download_lands_outside_its_folder_or_passes_for_friday(tmp_path: Path, packed: bytes,
                                                                            said: str) -> None:  # fmt: skip
    archive = tmp_path / "updates" / "0.7.9" / "Friday-0.7.9-linux-x86_64.tar.gz"
    archive.parent.mkdir(parents=True)
    archive.write_bytes(packed)
    with pytest.raises(net.UpdateError, match=said):
        net.unpack_linux(archive, archive.parent, "0.7.9")
    assert not (tmp_path / "escaped").exists() and not Path("/tmp/absolute").exists()
    assert not (archive.parent / "friday-0.7.9").exists()


def test_a_disk_that_fills_as_its_unpacked_is_said_as_one(app: App, site: Site, root: Path,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    """23 Dec, the second audit: a gigabyte once unpacked, so that's when it fills, and "press Update to try again" can
    only fill it again. Nothing of it stays."""

    def no_room(*_: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(tarfile.TarFile, "makefile", no_room)
    launch(app)
    shown = downloaded(app)
    assert shown["state"] == "failed"
    assert shown["message"] == "This computer's disk is full; free some space and press Update again."
    assert [p for p in (root / "updates").rglob("*") if p.is_file()] == []


def test_a_mac_download_is_still_a_disk_image_by_its_own_name(tmp_path: Path) -> None:
    def opener(request: urllib.request.Request, timeout: int) -> io.BytesIO:
        return io.BytesIO(IMAGE)

    got = net.download(entry("0.7.9", None), tmp_path, opener=opener, version="0.7.7")
    assert got.name == "Friday-0.7.9.dmg" and got.read_bytes() == IMAGE


# Putting it in


def test_right_away_it_waits_for_the_next_start_and_the_server_stops(app: App, site: Site, root: Path,
                                                                      stops: list) -> None:  # fmt: skip
    """By itself, once it's downloaded, whether a page is open or not (23 Dec, the second audit: it waited for the page,
    which hears nothing with its window closed or its tab gone; and logging out first dropped the download)."""
    launch(app)
    staged = downloaded(app)["staged"]
    assert (root / "pending").read_text() == f"{Path(staged).resolve()}\n"
    assert stops == ["shut down"] and linux_app.restart_asked  # to end with RESTART: started again (server/main.py)


@pytest.mark.parametrize("restart", ["now", "quit"])
def test_stopped_while_it_unpacks_nothing_goes_in(app: App, site: Site, root: Path, stops: list, restart: str,
                                                  monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    """23 Dec, the last audit: it said "Stopped. Nothing was changed.", then put the version in and restarted."""
    begun, on, real = threading.Event(), threading.Event(), net.unpack_linux

    def slow(archive: Path, folder: Path, number: str) -> Path:
        begun.set()
        assert on.wait(20)
        return real(archive, folder, number)

    monkeypatch.setattr(net, "unpack_linux", slow)
    app.do("settings_set", key="updates", value={"restart": restart})
    launch(app)
    app.do("update_start")
    assert begun.wait(20)
    assert app.do("update_stop")["message"] == "Stopped. Nothing was changed."
    thread = updates.run_for(app.conn).thread
    on.set()
    thread.join(20)
    after = app.do("update_status")
    assert after["state"] == "idle" and after["staged"] is None and after["message"] == "Stopped. Nothing was changed."
    assert not (root / "pending").exists() and stops == [] and not linux_app.restart_asked
    assert not list((root / "updates").glob("*/friday-*")), "what was unpacked is gone"
    ready = downloaded(app)  # Update again: as if it had never been stopped
    assert ready["state"] == "ready" and (root / "pending").is_file()


def test_a_page_handing_it_over_too_doesnt_restart_friday_twice(app: App, site: Site, root: Path,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    waiting: list[tuple] = []

    class Later(threading.Timer):
        def start(self) -> None:
            waiting.append((self.interval, self.function))

        def is_alive(self) -> bool:
            return True

    monkeypatch.setattr(linux_app.threading, "Timer", Later)
    launch(app)
    downloaded(app)
    ((seconds, function),) = waiting
    assert seconds >= 2 and function is linux_app.restart, "the page asks each second: it shows that it's ready first"
    assert app.do("update_install")["state"] == "ready"
    assert len(waiting) == 1


def test_one_changed_on_the_disk_since_it_was_unpacked_says_so(app: App, site: Site, root: Path, stops: list,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(linux_app, "accepted", lambda staged: None)
    launch(app)
    shown = downloaded(app)
    assert shown["state"] == "failed" and "isn't a whole Friday" in shown["message"] and shown["staged"] is None
    assert stops == [] and not (root / "pending").exists()


def test_when_you_next_quit_it_waits_and_nothing_stops(app: App, site: Site, root: Path, stops: list) -> None:
    app.do("settings_set", key="updates", value={"restart": "quit"})
    launch(app)
    downloaded(app)
    assert (root / "pending").is_file() and stops == [] and not linux_app.restart_asked
    app.do("settings_set", key="updates", value={"restart": "now"})
    app.do("update_install")  # changed your mind before it did: the page hands it over again
    assert stops == ["shut down"]


class Restart(threading.Timer):
    """The restart into a version just put in, waiting for as long as the test does."""

    def start(self) -> None:
        pass

    def is_alive(self) -> bool:
        return not self.finished.is_set()


def on_the_test(app: App, site: Site, theirs: bool) -> None:
    """A test user, whose newest version, 0.7.9, is the test users' (`theirs`) or everyone's."""
    site.versions[1] |= {"test": theirs}
    launch(app)
    app.do("update_test_join", code="K7QF-29XM")
    assert finish(app)["test_user"]["name"] == "Ana"


@pytest.mark.parametrize("restart", ["now", "quit"])
@pytest.mark.parametrize("theirs", [True, False])
def test_a_test_version_waiting_to_go_in_doesnt_once_you_leave_the_test(
    app: App, site: Site, root: Path, theirs: bool, restart: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """23 Dec, the audit: "You're no longer a test user. You keep the version you have.", and the next start put the
    test version in. Everyone's goes on waiting."""
    monkeypatch.setattr(linux_app.threading, "Timer", Restart)
    app.do("settings_set", key="updates", value={"restart": restart})
    on_the_test(app, site, theirs)
    staged = downloaded(app)["staged"]
    assert (root / "pending").is_file() and staged is not None
    restarting = linux_app.restarting
    app.do("update_test_leave")
    left = finish(app)
    assert left["test_user"] is None
    assert (root / "pending").is_file() is not theirs
    assert [v["version"] for v in left["versions"]] == (["0.7.8"] if theirs else ["0.7.9", "0.7.8"])
    if restart == "now":
        assert restarting is not None and restarting.is_alive() is not theirs, "nor does Friday restart for it"
    if not theirs:
        return
    assert left["state"] == "idle" and left["staged"] is None
    app.do("update_test_join", code="K7QF-29XM")  # Undo: it's offered again, and goes in as any
    assert [v["version"] for v in finish(app)["versions"]] == ["0.7.9", "0.7.8"]
    assert not (root / "pending").exists(), "not before you press Update"
    assert downloaded(app)["state"] == "ready" and (root / "pending").is_file()
    assert (linux_app.restarting is not None and linux_app.restarting.is_alive()) is (restart == "now")


@pytest.mark.parametrize("restart", ["now", "quit"])
@pytest.mark.parametrize("theirs", [True, False])
def test_a_test_version_waiting_doesnt_go_in_once_youre_removed_in_the_hub(
    app: App, site: Site, root: Path, theirs: bool, restart: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """24 Dec, the user's answer: the look that hears of it, by itself within the hour, drops it as leaving does: the
    note start.sh goes by, and the version itself. Everyone's goes on waiting."""
    monkeypatch.setattr(linux_app.threading, "Timer", Restart)
    app.do("settings_set", key="updates", value={"restart": restart})
    on_the_test(app, site, theirs)
    staged = Path(downloaded(app)["staged"])
    restarting = linux_app.restarting
    site.removed = True
    updates.check_due(app.conn, app.now_utc + updates.HOUR_MIN, 1)
    after = app.do("update_status")
    assert after["test_user"]["known"] is False
    assert (root / "pending").is_file() is staged.is_dir() is not theirs
    assert (after["state"], after["staged"]) == (("idle", None) if theirs else ("ready", str(staged)))
    assert [v["version"] for v in after["versions"]] == (["0.7.8"] if theirs else ["0.7.9", "0.7.8"])
    if restart == "now":
        assert restarting is not None and restarting.is_alive() is not theirs, "nor does Friday restart for it"


@pytest.mark.parametrize("how", ["leaving", "removed"])
def test_dropped_in_the_moment_its_put_in_it_doesnt_go_in(
    app: App, site: Site, root: Path, stops: list, how: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """24 Dec: past the moment where it can be stopped, what it had been told was written over: it said it was ready,
    and went in."""
    on_the_test(app, site, True)
    accepted, asked = linux_app.accepted, []

    def meanwhile(staged: str | Path) -> Path | None:
        if not asked:  # as the fetch is about to leave it for the next start
            asked.append(staged)
            other = threading.Thread(target=drop)
            other.start()
            other.join(0.5)  # it may have to wait for the fetch
            others.append(other)
        return accepted(staged)

    def drop() -> None:
        page = new_app(root.parent)
        if how == "leaving":
            page.do("update_test_leave")
        else:
            site.removed = True
            updates.check_due(page.conn, page.now_utc, 1)

    others: list[threading.Thread] = []
    monkeypatch.setattr(linux_app, "accepted", meanwhile)
    monkeypatch.setattr(linux_app.threading, "Timer", Restart)
    app.do("update_start")
    fetching = updates.run_for(app.conn).thread
    assert fetching is not None
    fetching.join(20)
    assert len(others) == 1
    others[0].join(20)
    after = finish(app)
    assert (after["state"], after["staged"]) == ("idle", None)
    assert not (root / "pending").exists() and not (root / "updates" / "0.7.9").exists()
    assert linux_app.restarting is None or not linux_app.restarting.is_alive()


@pytest.mark.parametrize("theirs", [True, False])
def test_a_test_version_still_downloading_as_you_leave_the_test_is_stopped(
    app: App, site: Site, root: Path, theirs: bool, stops: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Everyone's goes on."""
    begun, on, real = threading.Event(), threading.Event(), net.unpack_linux

    def slow(archive: Path, folder: Path, number: str) -> Path:
        begun.set()
        assert on.wait(20)
        return real(archive, folder, number)

    monkeypatch.setattr(net, "unpack_linux", slow)
    on_the_test(app, site, theirs)
    app.do("update_start")
    assert begun.wait(20)
    app.do("update_test_leave")
    on.set()
    left = finish(app)
    assert left["test_user"] is None and left["state"] == ("idle" if theirs else "ready")
    assert (root / "pending").is_file() is not theirs
    assert stops == ([] if theirs else ["shut down"])


def test_installing_asks_for_a_download_first(app: App, site: Site, root: Path, stops: list) -> None:
    launch(app)
    with pytest.raises(Exception, match="press Update first"):
        app.do("update_install")
    assert not (root / "pending").exists() and stops == []


def test_only_the_linux_app_installs_this_way(app: App, site: Site, monkeypatch: pytest.MonkeyPatch,
                                              stops: list) -> None:  # fmt: skip
    monkeypatch.delenv("FRIDAY_APP_HOST", raising=False)
    with pytest.raises(Exception, match="Mac app puts a new version in itself"):
        app.do("update_install")
    assert stops == []


def test_only_a_whole_friday_in_updates_is_ever_put_in(root: Path, tmp_path: Path, stops: list) -> None:
    elsewhere = tmp_path / "elsewhere" / "friday-0.7.9"
    for place in (elsewhere, root / "updates" / "0.7.9" / "friday-0.7.9"):
        (place / "friday" / "python" / "bin").mkdir(parents=True)
        (place / "friday" / "python" / "bin" / "python3.12").write_text("")
        (place / "run.sh").write_text("")
        (place / "VERSION").write_text("0.7.9\n")
    assert not linux_app.install(elsewhere, now=True)
    sneaky = root / "updates" / "0.7.9" / "link"
    sneaky.symlink_to(elsewhere)
    assert not linux_app.install(sneaky, now=True)  # resolved: it's outside updates/
    (root / "updates" / "0.7.9" / "friday-0.7.9" / "VERSION").write_text("seven\n")
    assert not linux_app.install(root / "updates" / "0.7.9" / "friday-0.7.9", now=True)
    assert not (root / "pending").exists() and stops == []


def test_a_new_install_forgets_a_version_put_back(root: Path, stops: list) -> None:
    (root / "failed").write_text("0.7.8\n")
    place = root / "updates" / "0.7.9" / "friday-0.7.9"
    (place / "friday" / "python" / "bin").mkdir(parents=True)
    (place / "friday" / "python" / "bin" / "python3.12").write_text("")
    (place / "run.sh").write_text("")
    (place / "VERSION").write_text("0.7.9\n")
    assert linux_app.install(place, now=False)
    assert linux_app.put_back() is None


# Once it answers


def comes_up(answers: Callable[[], bool] = lambda: True) -> threading.Thread:
    """This server starts (server/main.py), and what's done once it `answers` is under way."""
    found = threading.Event()  # it answers once it's been found: on a quick computer it had come and gone by then
    linux_app.came_up(lambda: found.is_set() and answers(), lambda: False, every=0.01)
    asking = next(t for t in threading.enumerate() if t.name == "linux-came-up")
    found.set()
    return asking


def test_once_it_answers_nothing_is_put_back_and_only_two_versions_stay(root: Path) -> None:
    for number in ("0.7.5", "0.7.6", "0.7.8"):
        (root / "versions" / number).mkdir()
    (root / "previous").symlink_to("versions/0.7.6")
    (root / "trying").write_text("1\n")
    (root / "updates" / "0.7.8" / "friday-0.7.8").mkdir(parents=True)  # downloaded, then not used
    (root / "updates" / "0.7.9" / "friday-0.7.9").mkdir(parents=True)
    (root / "pending").write_text(f"{root / 'updates' / '0.7.9' / 'friday-0.7.9'}\n")  # waits for the next start
    comes_up().join(10)
    assert not (root / "trying").exists()
    assert sorted(p.name for p in (root / "versions").iterdir()) == ["0.7.6", "0.7.7"]
    assert sorted(p.name for p in (root / "updates").iterdir()) == ["0.7.9"]


# 24 Dec, the whole Linux run: 9.0.2.0 had just been put back, and while 9.0.1.0 was clearing its versions away the next
# one was downloaded. What wasn't waiting for the next start was cleared then too, the new version with it, half
# unpacked: "The download didn't hold this version of Friday"


@pytest.mark.parametrize("cleared", ["while it downloads", "once it's unpacked"])
def test_an_update_begun_while_old_versions_are_cleared_away_is_left_alone(
    app: App, site: Site, root: Path, monkeypatch: pytest.MonkeyPatch, cleared: str
) -> None:
    (root / "versions" / "0.7.6").mkdir()
    (root / "updates" / "0.7.8" / "friday-0.7.8").mkdir(parents=True)  # downloaded, then not used
    launch(app)
    heard = threading.Event()
    coming = comes_up(heard.is_set)

    def clear() -> None:
        heard.set()
        coming.join(10)
        assert not (root / "versions" / "0.7.6").exists()

    if cleared == "while it downloads":

        def serve(request: urllib.request.Request, timeout: int) -> io.BytesIO:
            answer = site(request, timeout)
            if request.full_url.endswith(".tar.gz"):
                clear()
            return answer

        monkeypatch.setattr("urllib.request.urlopen", serve)
    else:
        unpack = tarfile.TarFile.extractall

        def unpacked(self: tarfile.TarFile, *rest: object, **named: object) -> None:
            unpack(self, *rest, **named)  # type: ignore[arg-type]
            clear()

        monkeypatch.setattr(tarfile.TarFile, "extractall", unpacked)
    shown = downloaded(app)
    assert (shown["state"], shown["message"]) == ("ready", None)
    assert linux_app.waiting_version() == "0.7.9", "whole, and it goes in at the next start"
    assert [found.name for found in (root / "updates").iterdir()] == ["0.7.9"]


def test_one_begun_before_this_server_has_been_heard_to_answer_is_too(app: App, site: Site, root: Path) -> None:
    launch(app)
    heard = threading.Event()
    coming = comes_up(heard.is_set)
    assert downloaded(app)["state"] == "ready"
    heard.set()
    coming.join(10)
    assert linux_app.waiting_version() == "0.7.9"


def test_what_a_stopped_friday_left_half_unpacked_goes_though_the_same_version_comes_again(
    app: App, site: Site, root: Path
) -> None:
    (root / "updates" / "0.7.9" / "friday-0.7.9").mkdir(parents=True)
    (root / "updates" / "0.7.9" / "half.part").write_text("half of it")
    launch(app)
    heard = threading.Event()
    coming = comes_up(heard.is_set)
    assert not list((root / "updates").iterdir()), "out of the way before anyone can ask for an update"
    assert downloaded(app)["state"] == "ready"
    heard.set()
    coming.join(10)
    assert linux_app.waiting_version() == "0.7.9" and not (root / "updates" / "0.7.9" / "half.part").exists()
    assert sorted(p.name for p in root.iterdir()) == ["current", "pending", "updates", "versions"], "nothing left over"


def test_a_full_disk_at_the_start_never_keeps_friday_from_starting(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (root / "updates" / "0.7.8").mkdir(parents=True)
    (root / "trying").write_text("1\n")

    def full(**where: object) -> str:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(linux_app.tempfile, "mkdtemp", full)
    comes_up().join(10)
    assert not (root / "trying").exists(), "it came up, and nothing is put back"


def test_what_waits_for_the_next_start_is_never_moved(app: App, site: Site, root: Path) -> None:
    launch(app)
    assert downloaded(app)["state"] == "ready"
    comes_up().join(10)
    assert linux_app.waiting_version() == "0.7.9"


def test_the_macs_server_touches_no_folder_of_friday_for_linux(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "friday-app"
    (folder / "versions" / "0.1.0").mkdir(parents=True)
    (folder / "trying").write_text("1\n")
    monkeypatch.delenv("FRIDAY_APP_HOST", raising=False)
    monkeypatch.setenv("FRIDAY_APP_PATH", str(folder))
    linux_app.started()
    assert (folder / "trying").exists() and (folder / "versions" / "0.1.0").exists()
    assert linux_app.root() is None and linux_app.put_back() is None and not linux_app.install(folder, now=True)


def test_before_setup_has_a_time_zone_the_update_status_still_answers(tmp_path: Path, site: Site, root: Path) -> None:
    """6 Dec, end to end: the install line joined a test user's link before Setup, and Settings → Updates answered
    422 "timezone: not set yet" from then on. setup.sh now sets Friday up first, as the Mac app does; and the status
    answers either way."""
    from friday.core.db import connect

    app = App(connect(tmp_path / "fresh.db"), 1_000_000)  # no time zone, no sleep: as Friday first starts
    launch(app)
    shown = app.do("update_status")
    assert shown["have"] == "0.7.7" and shown["last_checked"] is None and shown["versions"]


# Two lines of versions (16 Dec, the owner): everyone's versions end in .0 and test users' in .1 (Friday for Linux is
# test users' alone); its folders, what's put back and what goes in are named by the whole number


def test_on_the_lines_linux_is_offered_its_lines_versions_with_a_linux_download() -> None:
    feed = {"current": "0.9.2.1", "test_user": "Ana",
            "versions": [entry("0.9.2.1", None), entry("0.9.1.1", b"tar"), entry("0.9.5.0", b"tar")]}  # fmt: skip
    assert [v["version"] for v in net.newer(feed, "0.9.0.1", linux=True)] == ["0.9.1.1"]


def test_a_four_number_version_is_kept_dropped_put_back_and_put_in_as_any(root: Path, stops: list) -> None:
    for number in ("0.9.0.1", "0.9.1.1", "0.9.2.1"):
        (root / "versions" / number).mkdir()
    (root / "previous").symlink_to("versions/0.9.1.1")
    linux_app.started()
    assert sorted(p.name for p in (root / "versions").iterdir()) == ["0.7.7", "0.9.1.1"]  # older ones dropped
    (root / "failed").write_text("0.9.2.1\n")
    assert linux_app.put_back() == "0.9.2.1"
    place = root / "updates" / "0.9.3.1" / "friday-0.9.3.1"
    (place / "friday" / "python" / "bin").mkdir(parents=True)
    (place / "friday" / "python" / "bin" / "python3.12").write_text("")
    (place / "run.sh").write_text("")
    (place / "VERSION").write_text("0.9.3.1\n")
    assert linux_app.install(place, now=False)


def test_a_version_put_back_is_named_as_people_see_it(app: App, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """22 Dec: the last number is ours, never shown (16 Dec, the owner)."""
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.9.2.1")
    (root / "failed").write_text("0.9.3.1\n")
    shown = app.do("update_status")
    said = shown["message"]
    assert "Friday 0.9.3 (test) didn't start" in said and "Friday 0.9.2 (test) is back" in said, said
    assert shown["held"] == "Friday 0.9.3 (test) didn't start on this computer"
    assert ".3.1" not in said + shown["held"] and ".2.1" not in said


def test_the_app_menus_icon_is_fridays() -> None:
    """22 Dec: it was the web app's, October's placeholder. The app icon as the Mac has it, its corners rounded: a Linux
    desktop shows it as it is."""
    build = (Path(__file__).parents[2] / "Linux" / "build.sh").read_text()
    assert 'install -m 0644 "$REPO/site/images/icon.png" "$STAGE/friday.png"' in build
    assert (Path(__file__).parents[2] / "site" / "images" / "icon.png").is_file()


def test_linux_builds_a_four_number_version(tmp_path: Path) -> None:
    """Linux/build.sh takes VERSION's whole number (16 Dec); it stops at once, with no web app to build, past the
    check it used to fail."""
    import subprocess  # noqa: PLC0415

    repo = tmp_path / "repo"
    (repo / "Linux").mkdir(parents=True)
    (repo / "Linux" / "build.sh").write_bytes((Path(__file__).parents[2] / "Linux" / "build.sh").read_bytes())
    (repo / "VERSION").write_text("0.9.0.1\n")
    done = subprocess.run(["bash", str(repo / "Linux" / "build.sh")], capture_output=True, text=True, timeout=60,
                          env={"PATH": "/usr/bin:/bin", "FRIDAY_WEB_BUILT": "1", "HOME": str(tmp_path)})  # fmt: skip
    assert "isn't a version" not in done.stderr, done.stderr
