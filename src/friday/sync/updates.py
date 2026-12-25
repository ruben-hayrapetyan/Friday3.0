"""Friday's own updater, the network half: the update feed the admin hub writes
(`updates.json`: the current version and every offered version's notes), the newer versions in it, and a new version
fetched, checked against its checksum and unpacked from its disk image beside the app, ready for the Mac app to swap
in. Every Mac build but Friday Test reads the site's feed (Mac/build.sh). Friday names itself in each request
(`Friday/0.3.0 (Mac)`, or `(Linux)` from Friday for Linux): Cloudflare, in front of the site, refuses Python's own name
(error 1010). A test user's Friday
(H224) sends its device's key, in `X-Friday-Test-Key` (H233: from an invite, or from swapping the code typed before
invites; a Friday that still has only a code sends it in `X-Friday-Test-User`): the site then answers with the test
users' feed and lets their version be downloaded.

Friday for Linux (H251–H254, core/linux_app.py) reads the same feed, which for a test user's key gives a
version's Linux download beside its disk image (`"linux": {"url", "sha256", "bytes"}`); a version without one isn't
offered to it. Its download is a .tar.gz, unpacked here with nothing allowed outside its folder."""

import errno
import hashlib
import http.client
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

log = logging.getLogger("friday.updates")
TIMEOUT_S = 15
CHUNK = 1 << 20
TEST_USER_HEADER = "X-Friday-Test-User"
TEST_KEY_HEADER = "X-Friday-Test-Key"
LINUX_FILE = "Friday-{version}-linux-x86_64.tar.gz"


def on_linux() -> bool:
    """This is Friday for Linux (Linux/run.sh), not the Mac app's server."""
    return os.environ.get("FRIDAY_APP_HOST") == "linux"


class UpdateError(Exception):
    """Something that stopped an update, said in a sentence."""


class Refused(UpdateError):
    """The site answered that it has no such download for this Friday."""


def version_key(version: str) -> tuple[int, ...]:
    try:
        return tuple(int(part) for part in version.split("."))
    except ValueError as wrong:
        raise UpdateError(f"{version!r} isn't a version number") from wrong


def asking(
    url: str, version: str | None, test_code: str | None = None, test_key: str | None = None, body: dict | None = None
) -> urllib.request.Request:
    """A request that says it's Friday, and which version; this device's test-user key with it, else a code from before
    invites, if there is one; a JSON body makes it a POST."""
    headers = {"User-Agent": f"Friday/{version or 'dev'} ({'Linux' if on_linux() else 'Mac'})"}
    if test_key:
        headers[TEST_KEY_HEADER] = test_key
    elif test_code:
        headers[TEST_USER_HEADER] = test_code
    if body is None:
        return urllib.request.Request(url, headers=headers)
    headers["Content-Type"] = "application/json"
    return urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")


def fetch_feed(
    url: str,
    opener: Callable[..., Any] | None = None,
    *,
    version: str | None = None,
    test_code: str | None = None,
    test_key: str | None = None,
) -> dict:
    opener = opener or urllib.request.urlopen
    try:
        with opener(asking(url, version, test_code, test_key), timeout=TIMEOUT_S) as answer:
            feed = json.loads(answer.read())
    except (OSError, ValueError) as wrong:
        log.info("update feed %s: %s", url, wrong)
        raise UpdateError("couldn't reach Friday's site; it tries again next time") from wrong
    if not isinstance(feed, dict) or not isinstance(feed.get("versions"), list) or "current" not in feed:
        raise UpdateError("the update feed isn't in the expected shape")
    return feed


class InviteError(UpdateError):
    """An invite the site wouldn't take: `state` says why (used, gone, none, limited)."""

    def __init__(self, state: str) -> None:
        super().__init__(state)
        self.state = state


def post(url: str, body: dict, opener: Callable[..., Any] | None, version: str | None,
         test_code: str | None = None, test_key: str | None = None) -> tuple[int, dict]:  # fmt: skip
    """POST `body` to the site; its status and JSON answer (an error's too)."""
    opener = opener or urllib.request.urlopen
    try:
        with opener(asking(url, version, test_code, test_key, body=body), timeout=TIMEOUT_S) as answer:
            return getattr(answer, "status", 200), json.loads(answer.read())
    except urllib.error.HTTPError as refused:
        try:
            return refused.code, json.loads(refused.read())
        except ValueError:
            return refused.code, {}
    except (OSError, ValueError) as wrong:
        log.info("test users %s: %s", url, wrong)
        raise UpdateError("couldn't reach Friday's site; try again in a moment") from wrong


def join(site: str, invite: str, device: dict, opener: Callable[..., Any] | None = None, *,
         version: str | None = None, had: str | None = None) -> dict:  # fmt: skip
    """Use an invite (H233): this device's key and whose it is ({"key", "name"}); InviteError if the site refused it.
    The key this device had (`had`, from a code or an invite before) goes with it, so the site lists the device
    once, with its new key in that one's place (21 Nov: a Mac that swapped its code, then opened an invite, twice)."""
    status, answer = post(f"{site}/test/join", {"invite": invite, "device": device}, opener, version, test_key=had)
    if status == 200 and isinstance(answer.get("key"), str):
        return answer
    raise InviteError(str(answer.get("state") or "none"))


def swap(site: str, code: str, device: dict, opener: Callable[..., Any] | None = None, *,
         version: str | None = None) -> dict | None:  # fmt: skip
    """A code from before invites, swapped for this device's key ({"key", "name"}); None when the site doesn't (a
    code it doesn't know, or a site from before invites)."""
    status, answer = post(f"{site}/test/swap", {"device": device}, opener, version, test_code=code)
    return answer if status == 200 and isinstance(answer.get("key"), str) else None


def linux_download(entry: dict) -> dict | None:
    """A version's Linux download, as a download: its version, and the file's url, checksum and size; None when the
    feed has no Linux build of it."""
    linux = entry.get("linux")
    if not isinstance(linux, dict) or not all(isinstance(linux.get(k), str) for k in ("url", "sha256")):
        return None
    return {"version": entry["version"], "url": linux["url"], "sha256": linux["sha256"], "bytes": linux.get("bytes")}


# Two lines of versions (16 Dec, the owner): a version's fourth number says whose it is, everyone's (.0) or test users'
# (.1), and the two lines' first three numbers don't line up ("the test users can be on 0.8.12.1 and the public can be
# on 0.8.2.0"). A version from before the lines has three numbers.
EVERYONE, TEST = 0, 1


def line(version: str) -> int | None:
    """Whose line a version is on: EVERYONE, TEST, or None for one from before the lines."""
    parts = version_key(version)
    if len(parts) == 3:
        return None
    if len(parts) != 4 or parts[3] not in (EVERYONE, TEST):
        raise UpdateError(f"{version!r} isn't a version number")
    return parts[3]


def shown(version: str) -> str:
    """A version as people see it: never its last number; a test users' one says so ("0.9.0 (test)")."""
    which = line(version)
    if which is None:
        return version
    first = ".".join(version.split(".")[:3])
    return f"{first} (test)" if which == TEST else first


def updates_from(version: str, have: str) -> bool:
    """Whether `version` would update the one you have: newer on your line, or a move to the other line whatever its
    number (offered only when you join or leave test users: newer())."""
    mine, theirs = line(have), line(version)
    if mine is None or theirs is None or mine == theirs:
        return version_key(version) > version_key(have)
    return True


# The last of everyone's versions that stops while starting on a setting it doesn't know (23 Dec, the audit); a later
# one passes it over (planner/store.py load_settings). From before: which it can't open is in commands/updates.py.
CANT_OPEN_NEWER = (0, 8, 2)


def newer(feed: dict, have: str, test_user: bool | None = None, newer_data: bool = False,
          linux: bool = False) -> list[dict]:  # fmt: skip
    """The versions offered to you, newest first, each with its notes (H139): your line's newer than yours. Your line
    is test users' while you're one (`test_user`, else what the feed says: a test users' feed names them); on another
    line than yours (you've joined or left), that line's newest, whatever its number. A version from before the lines
    goes on to its owner's line; a feed from before them is read by number alone. With `newer_data`, settings here
    that CANT_OPEN_NEWER and before stop at, neither is offered in place of a later one. For Friday for Linux, only
    those with a Linux download."""
    if test_user is None:
        test_user = isinstance(feed.get("test_user"), str)
    want = TEST if test_user else EVERYONE
    usable = [v for v in feed["versions"] if not linux or linux_download(v)]
    on_line = [v for v in usable if line(v["version"]) == want]
    newest_first = lambda found: sorted(found, key=lambda v: version_key(v["version"]), reverse=True)  # noqa: E731
    if all(line(v["version"]) is None for v in feed["versions"]):  # a feed from before the lines
        return newest_first([v for v in usable if version_key(v["version"]) > version_key(have)])
    mine = line(have)
    if mine is not None and mine != want:
        opens = [v for v in on_line if not (newer_data and version_key(v["version"])[:3] <= CANT_OPEN_NEWER)]
        return newest_first(opens)[:1]
    return newest_first([v for v in on_line if version_key(v["version"]) > version_key(have)])


FULL = "this computer's disk is full; free some space and press Update again"


def this_macos() -> str:
    """This Mac's macOS ("14.6.1"); nothing on another computer."""
    return platform.mac_ver()[0]


def numbers(macos: object) -> tuple[int, ...] | None:
    """A macOS version to compare, "26" the same as "26.0"; None for one that says nothing."""
    found = re.fullmatch(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?", str(macos or ""))
    return tuple(int(part or 0) for part in found.groups()) if found else None


def runs_here(entry: dict) -> bool:
    """Whether this Mac's macOS is late enough for a version, as its feed says (25 Dec: the feed said so all along, and
    nothing read it). Friday for Linux goes by its Linux download (`newer`)."""
    needs, has = numbers(entry.get("minimum_macos")), numbers(this_macos())
    return on_linux() or needs is None or has is None or has >= needs


def full(wrong: BaseException) -> bool:
    if isinstance(wrong, subprocess.CalledProcessError):  # ditto's words (23 Dec, the audit)
        return b"No space left" in (wrong.stderr or b"") or b"quota exceeded" in (wrong.stderr or b"")
    return isinstance(wrong, OSError) and wrong.errno in (errno.ENOSPC, errno.EDQUOT)


def download(
    entry: dict,
    folder: Path,
    progress: Callable[[float], None] = lambda done: None,
    cancelled: Callable[[], bool] = lambda: False,
    opener: Callable[..., Any] | None = None,
    *,
    version: str | None = None,
    test_code: str | None = None,
    test_key: str | None = None,
    name: str | None = None,
) -> Path:
    """The version's disk image (or the file `name`, Friday for Linux's), saved in `folder` and checked against the
    feed's checksum before it's kept."""
    opener = opener or urllib.request.urlopen
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (name or f"Friday-{entry['version']}.dmg")
    partial = folder / f"{target.name}.part"
    digest = hashlib.sha256()
    total = max(int(entry.get("bytes") or 0), 1)
    got = 0
    try:
        with (
            opener(asking(entry["url"], version, test_code, test_key), timeout=TIMEOUT_S) as answer,
            partial.open("wb") as out,
        ):
            whole = int((getattr(answer, "headers", None) or {}).get("Content-Length") or 0)
            while chunk := answer.read(CHUNK):
                if cancelled():
                    raise UpdateError("the update was stopped")
                out.write(chunk)
                digest.update(chunk)
                got += len(chunk)
                progress(min(got / total, 1.0))
            if got < whole:  # the connection closed part way, which Python says nothing of (23 Dec, the audit)
                raise http.client.IncompleteRead(b"", whole - got)
    except (OSError, http.client.HTTPException) as wrong:
        partial.unlink(missing_ok=True)
        log.info("update download %s: %s", entry["url"], wrong)
        if full(wrong):
            raise UpdateError(FULL) from wrong
        refused = isinstance(wrong, urllib.error.HTTPError) and wrong.code in (403, 404, 410)
        error = Refused if refused else UpdateError
        raise error("the download didn't finish; check the connection and press Update again") from wrong
    except UpdateError:
        partial.unlink(missing_ok=True)
        raise
    if digest.hexdigest() != entry["sha256"]:
        partial.unlink(missing_ok=True)
        raise UpdateError("the download isn't the file the site published (its checksum differs)")
    partial.replace(target)
    return target


def let_go(disk: str, run: Callable[..., Any] = subprocess.run) -> None:
    """An attached disk image let go of, by its disk (/dev/disk9). By the folder it's opened in, a busy Mac could close
    the folder and keep the disk, which nothing found again: each update left one until the Mac was restarted (25 Dec).
    Busy, it's asked again, then made to."""
    for asked, force in ((0, []), (1, []), (2, []), (4, []), (0, ["-force"])):
        time.sleep(asked)
        with suppress(subprocess.SubprocessError, OSError):
            if run(["hdiutil", "detach", "-quiet", *force, disk], capture_output=True, timeout=60).returncode == 0:
                return
    log.info("the disk image stays attached: %s", disk)


def unpack(image: Path, folder: Path, run: Callable[..., Any] = subprocess.run) -> Path:
    """Friday.app copied out of the disk image into `folder`, file times kept (the compiled planner is checked
    against them); the image is let go of afterwards. Copied beside its place and put there by a rename, so what's
    there is always a whole Friday or none (23 Dec, the audit: one already waiting for you to quit was deleted and
    copied afresh in place, and quitting meanwhile swapped half an app in)."""
    staged = folder / "Friday.app"
    partial, before = folder / "unpacking.app", folder / "replaced.app"
    for left in (partial, before):  # by one that was interrupted
        shutil.rmtree(left, ignore_errors=True)
    mount = Path(tempfile.mkdtemp(prefix="friday-update-"))
    try:
        attached = run(["hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", str(mount), str(image)],
                       check=True, capture_output=True, text=True, timeout=120)  # fmt: skip
        try:
            run(["ditto", str(mount / "Friday.app"), str(partial)], check=True, capture_output=True, timeout=600)
        finally:
            disk = re.search(r"^(/dev/disk\d+)\s", attached.stdout, re.MULTILINE)
            let_go(disk[1] if disk else str(mount), run)
    except (subprocess.SubprocessError, OSError) as wrong:
        log.info("update disk image %s: %s", image, wrong)
        shutil.rmtree(partial, ignore_errors=True)
        if full(wrong):
            raise UpdateError(FULL) from wrong
        raise UpdateError("couldn't open the new version's disk image; press Update to try again") from wrong
    finally:
        shutil.rmtree(mount, ignore_errors=True)
    if not (partial / "Contents" / "MacOS").is_dir():
        shutil.rmtree(partial, ignore_errors=True)
        raise UpdateError("the disk image didn't hold Friday")
    if staged.exists():
        staged.rename(before)
    partial.rename(staged)
    shutil.rmtree(before, ignore_errors=True)
    return staged


def unpack_linux(archive: Path, folder: Path, version: str) -> Path:
    """Friday for Linux unpacked from its download into `folder` (friday-VERSION/, file times kept: the compiled
    planner is checked against them). Nothing in it may land outside `folder`, or be a device or a link out
    (tarfile's "data" filter); it must be the version the feed named, whole: its run.sh and its Python there."""
    staged = folder / f"friday-{version}"
    if staged.exists():
        shutil.rmtree(staged)
    try:
        with tarfile.open(archive, "r:gz") as packed:
            names = packed.getnames()
            inside = [n == staged.name or (n.startswith(f"{staged.name}/") and ".." not in n.split("/")) for n in names]
            if not names or not all(inside):
                raise UpdateError("the download holds something other than Friday")
            packed.extractall(folder, filter="data")
    except (tarfile.TarError, OSError, EOFError) as wrong:
        shutil.rmtree(staged, ignore_errors=True)
        log.info("update archive %s: %s", archive, wrong)
        if full(wrong):
            raise UpdateError(FULL) from wrong
        raise UpdateError("couldn't unpack the new version; press Update to try again") from wrong
    found = (staged / "VERSION").read_text().strip() if (staged / "VERSION").is_file() else ""
    whole = (staged / "run.sh").is_file() and (staged / "friday" / "python" / "bin" / "python3.12").is_file()
    if found != version or not whole:
        shutil.rmtree(staged, ignore_errors=True)
        raise UpdateError("the download didn't hold this version of Friday")
    return staged
