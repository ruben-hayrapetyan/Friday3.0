"""Glass box: the updater's network half (sync/updates.py). The feed read and checked, the newer versions in it, a
disk image downloaded with its progress and kept only when its checksum matches, and Friday.app unpacked from a real
disk image (on a Mac). The network is a stand-in throughout."""

import errno
import hashlib
import http.client
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from friday.sync import updates
from friday.sync.updates import UpdateError

IMAGE = b"a disk image" * 1000


def answer(body: bytes, asked: list | None = None):  # noqa: ANN201
    def opener(request, timeout):  # noqa: ANN001, ANN202
        if asked is not None:
            asked.append(request)
        return io.BytesIO(body)

    return opener


def entry(version: str = "0.2.0", body: bytes = IMAGE) -> dict:
    return {"version": version, "url": f"https://site/downloads/Friday-{version}.dmg",
            "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}  # fmt: skip


def test_the_feed_is_read_and_its_shape_checked() -> None:
    feed = {"current": "0.2.0", "versions": [entry()]}
    assert updates.fetch_feed("https://site/updates.json", answer(json.dumps(feed).encode())) == feed
    with pytest.raises(UpdateError, match="expected shape"):
        updates.fetch_feed("https://site/updates.json", answer(b'{"versions": "no"}'))

    def unreachable(request: object, timeout: int) -> io.BytesIO:
        raise OSError("no route to host")

    with pytest.raises(UpdateError, match="couldn't reach Friday's site"):
        updates.fetch_feed("https://site/updates.json", unreachable)


def test_every_request_says_it_is_friday_and_which_version(tmp_path: Path) -> None:
    asked: list = []
    feed = {"current": "0.2.0", "versions": [entry()]}
    updates.fetch_feed("https://site/updates.json", answer(json.dumps(feed).encode(), asked), version="0.3.0")
    updates.download(entry(), tmp_path, opener=answer(IMAGE, asked), version="0.3.0")
    assert [r.full_url for r in asked] == ["https://site/updates.json", "https://site/downloads/Friday-0.2.0.dmg"]
    assert {r.get_header("User-agent") for r in asked} == {"Friday/0.3.0 (Mac)"}  # never Python's own name
    assert updates.asking("https://site/updates.json", None).get_header("User-agent") == "Friday/dev (Mac)"


def test_only_newer_versions_count_newest_first_by_number_not_by_text() -> None:
    feed = {"current": "0.10.0", "versions": [entry("0.9.0"), entry("0.10.0"), entry("0.1.0")]}
    assert [v["version"] for v in updates.newer(feed, "0.2.0")] == ["0.10.0", "0.9.0"]
    assert updates.newer(feed, "0.10.0") == []


def test_a_download_is_kept_only_when_its_checksum_matches(tmp_path: Path) -> None:
    seen: list[float] = []
    kept = updates.download(entry(), tmp_path, progress=seen.append, opener=answer(IMAGE))
    assert kept.read_bytes() == IMAGE and seen[-1] == 1.0 and seen == sorted(seen)
    with pytest.raises(UpdateError, match="checksum differs"):
        updates.download(entry("0.3.0"), tmp_path, opener=answer(b"something else"))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Friday-0.2.0.dmg"]  # nothing half-kept


def test_a_stopped_download_leaves_nothing(tmp_path: Path) -> None:
    with pytest.raises(UpdateError, match="stopped"):
        updates.download(entry(), tmp_path, cancelled=lambda: True, opener=answer(IMAGE))
    assert list(tmp_path.iterdir()) == []


def test_a_version_that_isnt_a_number_is_said_so() -> None:
    with pytest.raises(UpdateError, match="'0.3-beta' isn't a version number"):
        updates.newer({"current": "0.3-beta", "versions": [entry("0.3-beta")]}, "0.2.0")


def test_a_download_cut_off_leaves_nothing_and_says_try_again(tmp_path: Path) -> None:
    class CutOff(io.BytesIO):
        def read(self, size: int = -1) -> bytes:
            if self.tell():
                raise ConnectionResetError("connection reset by peer")
            return super().read(10)

    with pytest.raises(UpdateError, match="didn't finish; check the connection"):
        updates.download(entry(), tmp_path, opener=lambda request, timeout: CutOff(IMAGE))
    assert list(tmp_path.iterdir()) == []


def test_a_full_disk_is_said_as_one_not_as_the_connection(tmp_path: Path) -> None:
    """23 Dec, an audit: "check the connection" sent you to the wrong thing."""

    class Full(io.BytesIO):
        def read(self, size: int = -1) -> bytes:
            raise OSError(errno.ENOSPC, "No space left on device")

    with pytest.raises(UpdateError, match="disk is full; free some space and press Update again"):
        updates.download(entry(), tmp_path, opener=lambda request, timeout: Full(IMAGE))
    assert list(tmp_path.iterdir()) == []


class Hdiutil:
    """hdiutil and ditto, stood in for: attaching "mounts" `holds` (a folder standing for the image's contents) as
    disk9. `busy`: how many times it won't let go of it."""

    def __init__(self, holds: Path, fails: str | None = None, busy: int = 0) -> None:
        self.holds, self.fails, self.busy = holds, fails, busy
        self.ran: list[str] = []
        self.detached: list[str] = []

    def __call__(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        verb = command[1] if command[0] == "hdiutil" else command[0]
        self.ran.append(verb)
        if verb == "detach":
            self.detached.append(" ".join(command[2:]))
            self.busy -= 1
            return subprocess.CompletedProcess(command, 16 if self.busy >= 0 else 0, "", "")
        if verb == self.fails:
            raise subprocess.CalledProcessError(1, command)
        if verb == "attach":
            mount = Path(command[command.index("-mountpoint") + 1])
            for part in self.holds.iterdir():
                (mount / part.name).symlink_to(part)
        if verb == "ditto" and Path(command[1]).exists():
            shutil.copytree(Path(command[1]).resolve(), command[2])
        said = "Checksumming…\n/dev/disk9 \tGUID_partition_scheme \t\n/dev/disk10s1 \t41504653 \t/somewhere\n"
        return subprocess.CompletedProcess(command, 0, said if verb == "attach" else "", "")


def contents(tmp_path: Path, with_friday: bool) -> Path:
    holds = tmp_path / "image"
    (holds / ("Friday.app" if with_friday else "Other.app") / "Contents" / "MacOS").mkdir(parents=True)
    return holds


def test_a_version_unpacked_before_is_replaced(tmp_path: Path) -> None:
    old = tmp_path / "out" / "Friday.app" / "Contents" / "Resources" / "old-version"
    old.parent.mkdir(parents=True)
    old.write_text("0.1.0")
    run = Hdiutil(contents(tmp_path, with_friday=True))
    staged = updates.unpack(tmp_path / "Friday.dmg", tmp_path / "out", run=run)
    assert (staged / "Contents" / "MacOS").is_dir() and not old.exists()
    assert run.ran == ["attach", "ditto", "detach"]


def test_an_image_without_friday_is_refused_and_let_go(tmp_path: Path) -> None:
    run = Hdiutil(contents(tmp_path, with_friday=False))
    with pytest.raises(UpdateError, match="didn't hold Friday"):
        updates.unpack(tmp_path / "Friday.dmg", tmp_path / "out", run=run)
    assert run.ran == ["attach", "ditto", "detach"]


@pytest.mark.parametrize("fails", ["attach", "ditto"])
def test_an_image_that_cant_be_opened_or_copied_says_press_update_again(tmp_path: Path, fails: str) -> None:
    run = Hdiutil(contents(tmp_path, with_friday=True), fails=fails)
    with pytest.raises(UpdateError, match="press Update to try again"):
        updates.unpack(tmp_path / "Friday.dmg", tmp_path / "out", run=run)
    assert run.ran == (["attach"] if fails == "attach" else ["attach", "ditto", "detach"])  # let go once attached


@pytest.mark.parametrize(("busy", "asked"), [
    (0, ["-quiet /dev/disk9"]),
    (2, ["-quiet /dev/disk9"] * 3),
    (9, ["-quiet /dev/disk9"] * 4 + ["-quiet -force /dev/disk9"]),
])  # fmt: skip
def test_the_image_is_let_go_of_by_its_disk_until_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, busy: int, asked: list[str]
) -> None:
    """25 Dec: let go of by its folder on a busy Mac, the folder went and the disk stayed, of an image deleted since:
    one more left behind by each update until the Mac was restarted."""
    waited: list[float] = []
    monkeypatch.setattr(updates.time, "sleep", waited.append)
    run = Hdiutil(contents(tmp_path, with_friday=True), busy=busy)
    assert updates.unpack(tmp_path / "Friday.dmg", tmp_path / "out", run=run).is_dir(), (
        "the version is there all the same"
    )
    assert run.detached == asked and sum(waited) < 10


def disk_image(tmp_path: Path, with_friday: bool) -> Path:
    stage = tmp_path / "stage"
    (stage / ("Friday.app" if with_friday else "Other.app") / "Contents" / "MacOS").mkdir(parents=True)
    image = tmp_path / "Friday.dmg"
    subprocess.run(["hdiutil", "create", "-quiet", "-volname", "Friday", "-srcfolder", str(stage), "-format", "ULFO",
                    str(image)], check=True)  # fmt: skip
    return image


@pytest.mark.skipif(sys.platform != "darwin", reason="hdiutil opens disk images")
def test_friday_is_unpacked_from_a_real_disk_image_and_the_image_let_go(tmp_path: Path) -> None:
    staged = updates.unpack(disk_image(tmp_path, with_friday=True), tmp_path / "out")
    assert (staged / "Contents" / "MacOS").is_dir() and staged.name == "Friday.app"
    mounted = subprocess.run(["hdiutil", "info"], capture_output=True, text=True).stdout
    assert str(tmp_path) not in mounted  # detached again


@pytest.mark.skipif(sys.platform != "darwin", reason="hdiutil opens disk images")
def test_a_disk_image_without_friday_is_refused(tmp_path: Path) -> None:
    with pytest.raises(UpdateError, match="disk image"):
        updates.unpack(disk_image(tmp_path, with_friday=False), tmp_path / "out")


def test_a_test_users_code_goes_in_its_own_header_and_only_when_there_is_one() -> None:
    """H224: the site reads the code from X-Friday-Test-User; without one the request is as it always was."""
    plain = updates.asking("https://site/updates.json", "0.5.3")
    assert plain.get_header("X-friday-test-user") is None and plain.get_header("User-agent") == "Friday/0.5.3 (Mac)"
    coded = updates.asking("https://site/updates.json", "0.5.3", "K7QF-29XM")
    assert coded.get_header("X-friday-test-user") == "K7QF-29XM"
    asked: list = []
    feed = {"current": "0.2.0", "versions": [entry()]}
    updates.fetch_feed("https://site/updates.json", answer(json.dumps(feed).encode(), asked), test_code="K7QF-29XM")
    assert asked[0].get_header("X-friday-test-user") == "K7QF-29XM"


# Two lines of versions (16 Dec, the owner): everyone's end in .0, test users' in .1, and the two lines' first three
# numbers don't line up ("the test users can be on 0.8.12.1 and the public can be on 0.8.2.0"); neither sees the last.


def test_a_versions_last_number_says_whose_line_it_is() -> None:
    assert updates.line("0.8.0.0") == updates.EVERYONE and updates.line("0.10.2.0") == updates.EVERYONE
    assert updates.line("0.9.0.1") == updates.TEST
    assert updates.line("0.6.18") is None  # from before the lines
    with pytest.raises(UpdateError):
        updates.line("0.9.0.2")  # no third line


def test_a_version_is_shown_without_its_last_number() -> None:
    assert [updates.shown(v) for v in ("0.8.0.0", "0.8.12.1", "0.10.0.0", "0.6.18")] == [
        "0.8.0", "0.8.12 (test)", "0.10.0", "0.6.18"]  # fmt: skip


def lined(*numbers: str) -> dict:
    return {"current": numbers[0], "versions": [entry(n) for n in numbers]}


def test_each_line_is_offered_only_its_own_newer_versions() -> None:
    feed = lined("0.9.0.0", "0.8.12.1", "0.8.2.0", "0.8.1.0", "0.8.3.1")
    assert [v["version"] for v in updates.newer(feed, "0.8.1.0", test_user=False)] == ["0.9.0.0", "0.8.2.0"]
    assert [v["version"] for v in updates.newer(feed, "0.8.3.1", test_user=True)] == ["0.8.12.1"]
    assert updates.newer(feed, "0.8.12.1", test_user=True) == []  # everyone's 0.9.0.0 isn't test users'


def test_changing_line_offers_the_other_lines_newest_whatever_its_number() -> None:
    feed = lined("0.8.12.1", "0.8.2.0", "0.8.1.0")
    assert [v["version"] for v in updates.newer(feed, "0.8.12.1", test_user=False)] == ["0.8.2.0"]  # left
    assert [v["version"] for v in updates.newer(feed, "0.8.2.0", test_user=True)] == ["0.8.12.1"]  # joined
    assert updates.newer(lined("0.8.12.1"), "0.8.12.1", test_user=False) == []  # no version of everyone's to go to


def test_whether_a_test_user_comes_from_the_feed_when_not_said() -> None:
    feed = lined("0.8.12.1", "0.8.2.0") | {"test_user": "Ana"}
    assert [v["version"] for v in updates.newer(feed, "0.8.1.1")] == ["0.8.12.1"]
    public = lined("0.8.2.0") | {"test_user": None}
    assert [v["version"] for v in updates.newer(public, "0.8.12.1")] == ["0.8.2.0"]


def test_a_version_from_before_the_lines_goes_on_to_its_owners_line() -> None:
    feed = lined("0.8.12.1", "0.8.2.0", "0.6.18")
    assert [v["version"] for v in updates.newer(feed, "0.6.18", test_user=False)] == ["0.8.2.0"]
    assert [v["version"] for v in updates.newer(feed, "0.7.12", test_user=True)] == ["0.8.12.1"]


def test_a_version_updates_yours_when_it_is_newer_on_your_line_or_takes_you_to_another() -> None:
    assert updates.updates_from("0.8.2.0", "0.8.1.0") and not updates.updates_from("0.8.1.0", "0.8.2.0")
    assert updates.updates_from("0.8.2.0", "0.8.12.1")  # a move to everyone's line, whatever the number
    assert not updates.updates_from("0.8.12.1", "0.8.12.1")
    assert updates.updates_from("0.8.0.0", "0.6.18") and not updates.updates_from("0.6.17", "0.6.18")


def test_a_test_user_with_no_test_version_out_is_offered_nothing_of_everyones() -> None:
    """A feed on the lines with nothing on yours (test users' version taken back) offers nothing: the number rule is
    only for feeds from before the lines, and everyone's higher number says nothing of test users' line."""
    feed = lined("0.9.5.0", "0.9.4.0") | {"test_user": "Ana"}
    assert updates.newer(feed, "0.9.0.1") == []


@pytest.mark.parametrize("said", ["its length", "in pieces"])
def test_a_download_ended_early_says_it_didnt_finish(tmp_path: Path, said: str) -> None:
    """23 Dec, the audit: a connection closed cleanly part way gave a short file and no error, said as "isn't the file
    the site published", which reads as tampering. One sent in pieces ends in an error of its own."""

    class Answer(io.BytesIO):
        headers = {"Content-Length": str(len(IMAGE) + 700)} if said == "its length" else {}

        def read(self, size: int = -1) -> bytes:  # type: ignore[override]
            chunk = super().read(size)
            if not chunk and said == "in pieces":
                raise http.client.IncompleteRead(b"")
            return chunk

    with pytest.raises(UpdateError, match="didn't finish; check the connection"):
        updates.download(entry(), tmp_path, opener=lambda request, timeout: Answer(IMAGE))
    assert list(tmp_path.iterdir()) == []


def test_a_whole_download_of_another_file_is_still_said_to_be_one(tmp_path: Path) -> None:
    class Answer(io.BytesIO):
        headers = {"Content-Length": "14"}

    with pytest.raises(UpdateError, match="checksum differs"):
        updates.download(entry(), tmp_path, opener=lambda request, timeout: Answer(b"something else"))


def test_a_full_disk_while_unpacking_is_said_as_one_and_leaves_nothing(tmp_path: Path) -> None:
    class NoRoom(Hdiutil):
        def __call__(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess:
            done = super().__call__(command, **kwargs)
            if command[0] == "ditto":  # half of it copied
                raise subprocess.CalledProcessError(1, command, stderr=b"ditto: /x/Friday: No space left on device")
            return done

    with pytest.raises(UpdateError, match="disk is full; free some space and press Update again"):
        updates.unpack(tmp_path / "Friday.dmg", tmp_path / "out", run=NoRoom(contents(tmp_path, with_friday=True)))
    assert not (tmp_path / "out" / "Friday.app").exists()


def test_a_copy_that_failed_half_way_leaves_nothing(tmp_path: Path) -> None:
    class Broken(Hdiutil):
        def __call__(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess:
            done = super().__call__(command, **kwargs)
            if command[0] == "ditto":
                raise subprocess.TimeoutExpired(command, 600)
            return done

    with pytest.raises(UpdateError, match="press Update to try again"):
        updates.unpack(tmp_path / "Friday.dmg", tmp_path / "out", run=Broken(contents(tmp_path, with_friday=True)))
    assert not (tmp_path / "out" / "Friday.app").exists()


def test_a_lower_version_that_cant_open_your_data_isnt_offered() -> None:
    """23 Dec, the audit: leaving the test users, you were offered everyone's 0.8.2.0, which stops at a setting it
    doesn't know (your shortcuts) and never starts. Held until everyone's version is a later one."""
    feed = lined("0.9.3.1", "0.8.2.0", "0.8.1.0")
    assert updates.newer(feed, "0.9.3.1", test_user=False, newer_data=True) == []
    assert [v["version"] for v in updates.newer(feed, "0.9.3.1", test_user=False)] == ["0.8.2.0"]
    next_one = lined("0.9.3.1", "0.8.3.0", "0.8.2.0")
    assert [v["version"] for v in updates.newer(next_one, "0.9.3.1", test_user=False, newer_data=True)] == ["0.8.3.0"]
    joining = lined("0.9.3.1", "0.8.3.0")  # going up is never held
    assert [v["version"] for v in updates.newer(joining, "0.8.3.0", test_user=True, newer_data=True)] == ["0.9.3.1"]
