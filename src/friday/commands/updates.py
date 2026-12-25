"""Friday's own updater.

The Mac app starts its server with its version and the update feed's address (FRIDAY_APP_VERSION, FRIDAY_UPDATE_FEED):
every build but Friday Test (Mac/build.sh). It looks at launch, once a day after (the `updates` job), when Friday's
window opens or comes back after six hours or more (19 Nov), and when you press Check now in Settings → Updates (H208:
it looked once a month, and Friday's server runs for weeks, so a new version went unseen). A newer version shows as a
popup with every newer version's notes (H124, H139); Later puts that version off until the same time tomorrow, and a
newer one than it asks at once (H209). Update downloads it in the background, checks it and unpacks it beside the app,
then the Mac app swaps it in, right away or when you quit (H146). The first time the new version opens, what changed is
shown once (H118). Yours looks as a downloaded copy does (H169); a server without a feed (Friday Test, fridayd run from
the code) never looks, and Settings says so.

Test users (H224–H227): a code the hub made, typed in Settings → Updates, is kept with your data and sent with
every look and download from then on; the site answers with the test users' feed (their version on top) and whose code
it is, or that it doesn't know it. Leaving forgets the code, and you're offered everyone's newest version, which can
have a lower number (16 Dec: the two lines' numbers don't line up), unless it couldn't open your data. Someone removed
in the hub is offered the same from the next look that reaches the site; a test version that waited to go in doesn't,
either way (24 Dec), and one of everyone's waits on."""

import json
import logging
import os
import re
import shutil
import sqlite3
import threading
from collections.abc import Callable
from contextlib import nullcontext, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, NamedTuple

from friday.api.commands import TestInviteInput, TestUserJoinInput
from friday.api.types import Empty
from friday.api.views import TestUserOut, UpdateStatusOut, UpdateVersionOut
from friday.commands.connecting import data_file
from friday.commands.registry import Ctx, command, query
from friday.core import data_copy, linux_app
from friday.core.db import connect, one, transaction
from friday.core.items import FieldError
from friday.core.time import clock_time, to_local, to_zoned
from friday.planner.store import kv_get, kv_set, load_settings
from friday.sync import trying
from friday.sync import updates as net

log = logging.getLogger("friday.updates")
DAY_MIN = 24 * 60
HOUR_MIN = 60


@dataclass
class Run:
    """This server run's updater: a look or a download going on. What's downloading or waiting to go in is `state`; a
    look has fields of its own, so it never changes them (23 Dec, the audit: a version waiting for you to quit was
    forgotten at the next look, and a download begun while it looked was hidden)."""

    looked: bool = False  # the launch's look has been made
    looking: bool = False  # one you asked for is going on
    look_failed: str | None = None  # the last look's trouble, in words
    state: Literal["idle", "downloading", "ready", "failed"] = "idle"
    progress: float = 0.0
    message: str | None = None
    staged: str | None = None
    version: str | None = None  # the one being downloaded, or downloaded
    trying: bool = False  # downloaded: it's tried here before it's ready
    stop: threading.Event | None = None  # this download's own Stop; None once there's nothing left to stop
    thread: threading.Thread | None = field(default=None, repr=False)
    tell: Callable[[], None] = lambda: None  # that a look or a download has ended: the server tells the page

    def past(self, stop: threading.Event | None) -> bool:
        """Whether work with this Stop goes on past where it can be stopped: not if it was, whose word is the last."""
        with LOCK:
            if stop is not None and stop.is_set():
                return False
            self.stop = None
            return True


RUNS: dict[Path, Run] = {}
LOCK = threading.Lock()


def feed_url() -> str | None:
    return os.environ.get("FRIDAY_UPDATE_FEED") or None


def have() -> str | None:
    return os.environ.get("FRIDAY_APP_VERSION") or None


def staging_folder() -> Path:
    """Where a new version is unpacked: the user's Caches, on the same disk as Applications, so the swap is a rename."""
    chosen = os.environ.get("FRIDAY_UPDATE_DIR")
    return Path(chosen) if chosen else Path.home() / "Library" / "Caches" / "Friday" / "updates"


def cant_replace() -> str | None:
    """Why this copy couldn't swap a new version in (an account that can't write to Applications), or None."""
    where = os.environ.get("FRIDAY_APP_PATH")
    if not where or (os.access(Path(where).parent, os.W_OK) and os.access(where, os.W_OK)):
        return None
    if linux_app.is_linux_app():
        return f"this account can't write to {where}, where Friday is, so it can't put a new version in"
    return (f"this Mac account can't replace Friday in {Path(where).parent}, so download the new version from the "
            "site instead")  # fmt: skip


def run_for(conn: sqlite3.Connection) -> Run:
    with LOCK:
        return RUNS.setdefault(data_file(conn).parent, Run())


# Looking


def test_code(conn: sqlite3.Connection, user_id: int) -> str | None:
    """A code typed before invites, while it hasn't been swapped for this device's key."""
    found = kv_get(conn, "update_test_user", None, user_id)
    return found.get("code") if found and not found.get("key") else None


def test_key(conn: sqlite3.Connection, user_id: int) -> str | None:
    """This device's test-user key (H233), from an invite or a swapped code; never shown to the page."""
    found = kv_get(conn, "update_test_user", None, user_id)
    return found.get("key") if found else None


def is_test_user(conn: sqlite3.Connection, user_id: int) -> bool:
    """Whether Friday's site knows this Friday as a test user's: not before it has said (a code just typed), and not
    once it no longer does (a code it doesn't know, a device removed in the hub)."""
    joined = kv_get(conn, "update_test_user", None, user_id)
    return bool(joined) and joined.get("known") is True


def site() -> str:
    """Friday's site, where the feed is: https://friday-scheduler.com for …/updates.json."""
    return (feed_url() or "").rsplit("/", 1)[0]


def linux_system(release: Path = Path("/etc/os-release")) -> str | None:
    """The Linux it is, as it names itself ("Ubuntu 24.04.1 LTS"), or None."""
    with suppress(OSError):
        for line in release.read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"') or None
    return None


def this_device() -> dict:
    """What the hub lists this device as: the Mac's name and its system (a Linux computer's, its host name and its
    Linux)."""
    import platform  # noqa: PLC0415
    import subprocess  # noqa: PLC0415

    name = platform.node().removesuffix(".local")
    if linux_app.is_linux_app():
        return {"name": name, "system": linux_system() or f"Linux {platform.release()}"}
    with suppress(OSError, subprocess.SubprocessError):  # not a Mac, or no name set: its host name
        name = subprocess.run(["scutil", "--get", "ComputerName"], capture_output=True, text=True, timeout=3,
                              check=True).stdout.strip() or name  # fmt: skip
    mac = platform.mac_ver()[0]
    return {"name": name, "system": f"macOS {mac}" if mac else f"{platform.system()} {platform.release()}"}


def swapped(conn: sqlite3.Connection, user_id: int) -> None:
    """A code from before invites, swapped once for this device's key; kept as it was if the site doesn't."""
    code = test_code(conn, user_id)
    if not code:
        return
    try:
        got = net.swap(site(), code, this_device(), version=have())
    except net.UpdateError:
        return
    if got and test_code(conn, user_id) == code:  # still the code it swapped (you may have left meanwhile)
        kv_set(conn, "update_test_user", {"key": got["key"], "name": got.get("name"), "known": True}, user_id)
        conn.commit()


def check(conn: sqlite3.Connection, now_utc: int, user_id: int = 1) -> bool:
    """Read the feed and keep what's newer, with every version's notes (for what changed after updating). A test
    user's code goes with it, and what the site says of the code is kept. All of it is written at once, so the page
    never sees the code known before the versions it brings; and only if the code is still the one sent (you may
    have joined or left while it looked): False when the answer was for another code and was dropped."""
    url, mine = feed_url(), have()
    if not url or not mine:
        return True
    swapped(conn, user_id)
    code, key = test_code(conn, user_id), test_key(conn, user_id)
    feed = net.fetch_feed(url, version=mine, test_code=code, test_key=key)
    with transaction(conn) if not conn.in_transaction else nullcontext(conn):
        if test_code(conn, user_id) != code or test_key(conn, user_id) != key:
            return False
        name = feed.get("test_user") if isinstance(feed.get("test_user"), str) else None
        if key:  # a removed device's key gets the public feed, which says nobody: no longer a test user's
            kv_set(conn, "update_test_user", {"key": key, "name": name, "known": name is not None}, user_id)
        elif code:  # a site that doesn't answer about the code (one from before test users) doesn't know it
            kv_set(conn, "update_test_user", {"code": code, "name": name, "known": name is not None}, user_id)
        notes = kv_get(conn, "update_notes", {}, user_id)
        for entry in feed["versions"]:
            notes[entry["version"]] = entry
        kv_set(conn, "update_notes", notes, user_id)
        offers = net.newer(feed, mine, test_user=name is not None, newer_data=has_newer_data(conn),
                           linux=net.on_linux())  # fmt: skip
        kv_set(conn, "update_newer", [v["version"] for v in offers], user_id)
        kv_set(conn, "update_checked", now_utc, user_id)
    conn.commit()
    return True


def has_newer_data(conn: sqlite3.Connection) -> bool:
    """Whether the data holds a setting everyone's 0.8.2.0 stops at (sync/updates.py CANT_OPEN_NEWER): your own
    shortcuts, or a rule with a part it doesn't know, which left it unable to plan at all (24 Dec, the second
    audit)."""
    return (
        one(
            conn,
            "SELECT 1 FROM settings, json_tree(settings.value) AS part WHERE settings.key = 'shortcuts' "
            "OR (settings.key = 'rules' AND part.key IN (SELECT value FROM json_each(?))) LIMIT 1",
            [json.dumps(RULE_PARTS_SINCE)],
        )
        is not None
    )


# What a rule's scope or params may hold since 0.8.2 (tests/commands/test_rules_of_another_version.py has all it knew)
RULE_PARTS_SINCE = ("any_of", "beyond", "other_days")


def due(conn: sqlite3.Connection, now_utc: int, user_id: int = 1) -> bool:
    """At launch (once each run) and once a day after (H208); a test user's Friday every hour, so being removed in the
    hub, or a version released to test users, shows within the hour, not the next day (28 Nov, the user: someone
    removed as a test user still saw "test user" in their Friday)."""
    run = run_for(conn)
    last = kv_get(conn, "update_checked", None, user_id)
    every = HOUR_MIN if test_code(conn, user_id) or test_key(conn, user_id) else DAY_MIN
    return bool(feed_url()) and (not run.looked or last is None or now_utc - last >= every)


def put_off(conn: sqlite3.Connection, newest: str | None, now_utc: int, user_id: int) -> bool:
    """Whether Later put this version off and it isn't the same time tomorrow yet (H209): a newer one asks at once."""
    later = kv_get(conn, "update_later", None, user_id)
    return bool(later and newest and later["version"] == newest and now_utc < later["until"])


def check_due(conn: sqlite3.Connection, now_utc: int, user_id: int = 1) -> None:
    """The `updates` job: look when due; a failure is kept to show in Settings, never raised at you."""
    run = run_for(conn)
    run.looked = True
    if have() and kv_get(conn, "update_seen", None, user_id) is None:  # the first run: nothing to tell about
        kv_set(conn, "update_seen", have(), user_id)
        conn.commit()
    try:
        check(conn, now_utc, user_id)
        look_over(conn, run, user_id)
    except net.UpdateError as wrong:
        log.info("update check: %s", wrong)
        run.look_failed = f"Couldn't look for an update: {wrong}."


def look_over(conn: sqlite3.Connection, run: Run, user_id: int) -> None:
    """After a look that worked: what went wrong before it is over. A version waiting to go in waits on, and one
    downloading goes on, unless it isn't offered to you any more; one waiting gives way to a newer one too. What isn't
    offered to you leaves the disk, whoever unpacked it: this server may have started since."""
    found = [e["version"] for e in offered(conn, user_id)]
    with LOCK:
        run.look_failed = None
        if run.state == "failed":
            run.state, run.message = "idle", None
        still = found[:1] if run.state == "ready" else found
    if run.version is not None and run.version not in still:
        dont_put_in(run, {run.version})
    throw_away(lambda version: version not in found)


# What the page shows


def put_back() -> str | None:
    """A version that didn't start here, taken out again with the one you have now put back: by Linux/start.sh, or by
    the Mac app (Mac/Sources/Comeback.swift), which leaves its number in the updates folder. None once you have it."""
    if linux_app.is_linux_app():
        return linux_app.put_back()
    mine, found = have(), ""
    with suppress(OSError):
        found = (staging_folder() / PUT_BACK).read_text().strip()
    return found if mine and UNPACKED.fullmatch(found) and net.updates_from(found, mine) else None


PUT_BACK = "put-back"


def refused(conn: sqlite3.Connection, user_id: int) -> str | None:
    """The version that didn't start here when it was tried; None once this computer's system has changed since."""
    found = kv_get(conn, "update_refused", None, user_id)
    return found["version"] if found and found["system"] == system() else None


def system() -> str:
    return (linux_system() or "") if linux_app.is_linux_app() else net.this_macos()


class Held(NamedTuple):
    """A newer version that's out and not offered here: in a few words, and why in a sentence or two."""

    short: str
    why: str


def held(ctx: Ctx) -> Held | None:
    """The newest version you'd be offered on another computer, and not on this one (25 Dec): it didn't start here, or
    macOS is too old for it. Said in Settings → Updates, whose "up to date" wouldn't be so."""
    here = linux_app.computer_words("this Mac")
    if (bad := put_back()) is not None:
        return Held(f"Friday {net.shown(bad)} didn't start on {here}", put_back_said(ctx, bad))
    mine = have()
    for entry in newer_ones(ctx.conn, ctx.user_id):
        name = f"Friday {net.shown(entry['version'])}"
        if entry["version"] == refused(ctx.conn, ctx.user_id):
            return Held(f"{name} doesn't start on {here}",
                        f"{name} was tried on a copy of your data and didn't start on {here}, so it wasn't put in. "
                        f"You still have Friday {net.shown(mine or '')}, and nothing of yours changed. Friday will "
                        "offer you the next version instead.")  # fmt: skip
        if not net.runs_here(entry):
            needs = str(entry["minimum_macos"]).removesuffix(".0")
            return Held(f"{name} needs a newer macOS",
                        f"{name} needs macOS {needs} or later, and {here} has macOS {net.this_macos()}. Update macOS "
                        "in System Settings → General → Software Update, and Friday offers it here.")  # fmt: skip
    return None


def put_back_said(ctx: Ctx, bad: str) -> str:
    """Said in Settings → Updates until a newer version goes in, whatever looks for updates meanwhile. With what became
    of your data, which that version had changed for itself (24 Dec, the user's answer; core/data_copy.py)."""
    here = net.shown(have() or "")
    said = f"Friday {net.shown(bad)} didn't start on {linux_app.computer_words('this Mac')}, so Friday {here} is back."
    note = data_copy.note_in(data_file(ctx.conn).parent / data_copy.BACK)
    if note and note.version == bad:
        made = to_local(note.made // 60, ctx.tz) if ctx.settings["time"].timezone else None
        when = f" ({clock_time(made)} on {made:%B} {made.day})" if made else ""
        data = f"is back too, as it was just before that update{when}: what you did in Friday after that is lost"
    else:
        data = "couldn't be put back as it was before that update, so what that version changed stays"
    return f"{said} It won't be offered here again. Your data {data}."


def entry_out(entry: dict) -> UpdateVersionOut:
    notes = entry.get("notes", {})
    return UpdateVersionOut(
        version=entry["version"],
        shown=net.shown(entry["version"]),
        released=entry.get("released", ""),
        summary=notes.get("summary", ""),
        new=notes.get("new", []),
        changed=notes.get("changed", []),
        fixed=notes.get("fixed", []),
        test=bool(entry.get("test")),
    )


def whats_new(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """What changed since the version you last saw, newest first, until you've read it (H118): the notes kept from
    the checks made before updating, from your own line only (16 Dec: everyone's and test users' numbers don't line
    up); come from another line (you joined or left test users), what's new in the version you have."""
    mine, seen = have(), kv_get(conn, "update_seen", None, user_id)
    if not mine or not seen or not net.updates_from(mine, seen):
        return []
    notes = kv_get(conn, "update_notes", {}, user_id)
    line, low, high = net.line(mine), net.version_key(seen), net.version_key(mine)
    if line is not None and net.line(seen) not in (None, line):
        return [notes[mine]] if mine in notes else []
    between = [e for v, e in notes.items() if net.line(v) in (None, line) and low < net.version_key(v) <= high]
    return sorted(between, key=lambda e: net.version_key(e["version"]), reverse=True)


def newer_ones(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """The versions there are after yours, newest first, for this computer or not."""
    mine = have()
    notes = kv_get(conn, "update_notes", {}, user_id)
    newer = [notes[v] for v in kv_get(conn, "update_newer", [], user_id) if v in notes]
    if mine:  # what you've since installed isn't offered (a move to the other line is, whatever its number)
        newer = [e for e in newer if net.updates_from(e["version"], mine)]
    return newer


def offered(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """The versions there are to update to, newest first: what's shown, and what Update fetches. Not one that didn't
    start here, nor one for a later macOS than this Mac has (`held` says so)."""
    didnt_start = {put_back(), refused(conn, user_id)}
    return [e for e in newer_ones(conn, user_id) if e["version"] not in didnt_start and net.runs_here(e)]


def shown_state(run: Run) -> Literal["idle", "checking", "downloading", "ready", "failed"]:
    """How it's going, as the page shows it. The daily look that failed is "failed" too, as one you asked for is (24
    Dec, the audit: left "idle", Settings said "Friday is up to date" over why it couldn't look)."""
    if run.state in ("downloading", "ready"):
        return run.state
    if run.looking:
        return "checking"
    return "failed" if run.state == "idle" and run.message is None and run.look_failed else run.state


def status(ctx: Ctx) -> UpdateStatusOut:
    run = run_for(ctx.conn)
    mine = have()
    newer = offered(ctx.conn, ctx.user_id)
    checked = kv_get(ctx.conn, "update_checked", None, ctx.user_id)
    joined = kv_get(ctx.conn, "update_test_user", None, ctx.user_id)
    not_here = held(ctx)
    return UpdateStatusOut(
        checks=bool(feed_url() and mine),
        have=mine,
        have_shown=net.shown(mine) if mine else None,
        # with its zone (19 Nov: without it, a Mac in another zone than Friday's read it hours off: "just now" always)
        # before Setup has a time zone (Friday for Linux joins a test user's link first, 6 Dec), no time to show yet
        last_checked=to_zoned(checked, ctx.tz).isoformat(timespec="minutes")
        if checked is not None and ctx.settings["time"].timezone
        else None,
        state=shown_state(run),
        progress=run.progress,
        trying=run.trying and run.state == "downloading",
        message=run.message
        or (run.look_failed if run.state != "downloading" else None)
        or (not_here.why if not_here else None),
        held=not_here.short if not_here else None,
        versions=[entry_out(e) for e in newer],
        popup=bool(newer)
        and run.state in ("idle", "failed")  # up while it looks too: it went, and came back a second later (23 Dec)
        and not put_off(ctx.conn, newer[0]["version"] if newer else None, ctx.now_utc, ctx.user_id),
        whats_new=[entry_out(e) for e in whats_new(ctx.conn, ctx.user_id)],
        restart=ctx.settings["updates"].restart,
        staged=run.staged if run.state == "ready" else None,
        test_user=TestUserOut(
            code=joined.get("code"), name=joined.get("name"), known=joined.get("known"), device=bool(joined.get("key"))
        )
        if joined
        else None,  # fmt: skip
    )


@query("update_status")
def update_status(ctx: Ctx, inp: Empty) -> UpdateStatusOut:
    """Friday's version, whether a newer one is out with what each newer version changes, and how an update is
    going; what changed in the version you now have, until you've seen it."""
    return status(ctx)


# What you can do


def in_background(ctx: Ctx, run: Run, work: str) -> None:
    db = data_file(ctx.conn)
    now, user_id = ctx.now_utc, ctx.user_id
    stop, before = run.stop if work == "download" else None, run.thread

    def went_wrong(said: str) -> None:
        if work == "check":  # a download begun meanwhile, or a version waiting to go in, isn't the look's to change
            run.look_failed = said
            with LOCK:
                if run.state == "idle":
                    run.state = "failed"
        elif run.past(stop):
            run.state, run.message = "failed", said

    def go() -> None:
        if before is not None:
            before.join()  # a stopped one, still unpacking into the folder this one uses, which it then clears
        conn = connect(db)
        try:
            if work == "check":
                if not check(conn, now, user_id):  # you joined or left while it looked: once more, with the code now
                    check(conn, now, user_id)
                look_over(conn, run, user_id)
            else:
                fetch(conn, run, user_id, stop or threading.Event())
        except net.UpdateError as wrong:
            if not (isinstance(wrong, net.Refused) and not_yours_now(conn, run, now, user_id)):
                went_wrong(f"{str(wrong)[0].upper()}{str(wrong)[1:]}.")
        except Exception:  # the database busy, a full disk: left "checking", every later look was ignored (22 Dec)
            log.exception("update %s", work)
            what = "look for an update" if work == "check" else "download the update"
            went_wrong(f"Friday couldn't {what}. Try again.")
        finally:
            if work == "check":
                run.looking = False
            conn.close()
            run.tell()

    run.thread = threading.Thread(target=go, name=f"update-{work}", daemon=True)
    run.thread.start()


def not_yours_now(conn: sqlite3.Connection, run: Run, now_utc: int, user_id: int) -> bool:
    """The site refused a download: whether that's since the version isn't offered to you any more (you were removed as
    a test user, or it was taken back, after the last look). Looked into at once, so what's then shown is so (24 Dec,
    the user's answer: it said to check the connection and press Update again, which could only fail again)."""
    version = run.version or ""
    try:
        if not check(conn, now_utc, user_id):  # you joined or left while it looked
            check(conn, now_utc, user_id)
    except net.UpdateError:
        return False
    look_over(conn, run, user_id)
    if version in [e["version"] for e in offered(conn, user_id)]:
        return False
    with LOCK:
        if run.state == "idle" and run.message is None:  # Stop, pressed meanwhile, has said its own
            run.message = f"Friday {net.shown(version)} isn't offered to you any more, so nothing was downloaded."
    return True


def fetch(conn: sqlite3.Connection, run: Run, user_id: int, stop: threading.Event) -> None:
    newer = offered(conn, user_id)
    if not newer:
        raise net.UpdateError("there's no newer version to download")
    entry, name = newer[0], None
    newest = entry["version"]
    folder = staging_folder() / newest
    if net.on_linux():  # Friday for Linux: the version's Linux download, a .tar.gz (core/linux_app.py)
        entry = net.linux_download(entry)
        if entry is None:
            raise net.UpdateError(f"Friday {newest} has no Linux download yet")
        name = net.LINUX_FILE.format(version=newest)
    image = net.download(entry, folder, progress=lambda p: setattr(run, "progress", p),
                         cancelled=stop.is_set, version=have(), test_code=test_code(conn, user_id),
                         test_key=test_key(conn, user_id), name=name)  # fmt: skip
    try:
        staged = str(net.unpack_linux(image, folder, newest) if name else net.unpack(image, folder))
    finally:  # one that couldn't be unpacked too: kept, a full disk had less room for the next try (23 Dec, an audit)
        image.unlink(missing_ok=True)
    if not starts_here(conn, run, entry, Path(staged), stop, user_id):
        return
    now = restarts_now(conn, user_id)
    with LOCK:  # one step, for whoever stops or drops it: come half way, they were written over and it went in (24 Dec)
        going = not stop.is_set()
        if going:
            if name and not linux_app.install(staged, now, stop=2.0):  # the page asks each second
                raise net.UpdateError(NOT_WHOLE)
            run.staged, run.version, run.stop = staged, newest, None
            run.state, run.message, run.look_failed = "ready", None, None
    if not going:  # stopped while it unpacked: nothing was changed, as Stop said (23 Dec, the last audit)
        shutil.rmtree(folder, ignore_errors=True)


def starts_here(conn: sqlite3.Connection, run: Run, entry: dict, staged: Path, stop: threading.Event,
                user_id: int) -> bool:  # fmt: skip
    """Whether the version just unpacked starts on this computer, tried on a copy of your data (25 Dec, the user: "there
    shouldn't be a version that doesn't start"). One that doesn't leaves the disk and is written down, so it's neither
    put in nor offered again (`held` says why); nor is one that turns out to need a later macOS than the site said."""
    version = entry["version"]
    needs = None if net.on_linux() else trying.minimum_macos(staged)
    try:
        run.trying = True
        if net.runs_here({"minimum_macos": needs}):
            if stop.is_set() or trying.starts(staged, data_file(conn).parent, stop.is_set):
                return True
            kv_set(conn, "update_refused", {"version": version, "system": system()}, user_id)
        else:
            notes = kv_get(conn, "update_notes", {}, user_id)
            notes[version] = notes[version] | {"minimum_macos": needs}
            kv_set(conn, "update_notes", notes, user_id)
        conn.commit()
    except BaseException:
        shutil.rmtree(staged.parent, ignore_errors=True)
        raise
    finally:
        run.trying = False
    shutil.rmtree(staged.parent, ignore_errors=True)
    if run.past(stop):
        run.state, run.message, run.look_failed = "idle", None, None
    return False


NOT_WHOLE = "the downloaded version isn't a whole Friday: press Update to download it again"


def restarts_now(conn: sqlite3.Connection, user_id: int) -> bool:
    return load_settings(conn, user_id)["updates"].restart == "now"


def look_now(ctx: Ctx) -> UpdateStatusOut:
    if not feed_url() or not have():
        raise FieldError("updates", "this Friday is built from its code here, so it doesn't look for updates")
    run = run_for(ctx.conn)
    with LOCK:  # asked for from two windows at once: one look
        begin = not run.looking and run.state != "downloading"
        if begin:
            run.looking, run.look_failed = True, None
            if run.state != "ready":
                run.state, run.message = "idle", None
    if begin:
        in_background(ctx, run, "check")
    return status(ctx)


@command("update_check", logged=False)
def update_check(ctx: Ctx, inp: Empty) -> UpdateStatusOut:
    """Look for a newer Friday now (Settings → Updates). Returns at once; `update_status` says how it went."""
    return look_now(ctx)


CODE_LETTERS = re.compile(r"[A-Z0-9]{8}")


@command("update_test_join", logged=False)
def update_test_join(ctx: Ctx, inp: TestUserJoinInput) -> UpdateStatusOut:
    """Become a test user with the code you were given (H224): kept, and checked with the site now; from then on
    Friday is offered the versions released to test users. Returns at once; `update_status` says what the site said."""
    if not feed_url() or not have():
        raise FieldError("code", "this Friday doesn't look for updates, so it can't be a test user")
    typed = re.sub(r"[\s-]", "", inp.code.upper())
    if not CODE_LETTERS.fullmatch(typed):
        raise FieldError("code", "a test user's code is eight letters and digits, like K7QF-29XM")
    code = f"{typed[:4]}-{typed[4:]}"
    kv_set(ctx.conn, "update_test_user", {"code": code, "name": None, "known": None}, ctx.user_id)
    ctx.conn.commit()
    return look_now(ctx)


INVITE = re.compile(r"[A-Za-z0-9_-]{16,}")
REFUSED = {
    "used": "this invite was used already: it joins one device, once. Ask for a new one",
    "gone": "this invite has run out: invites last a day. Ask for a new one",
    "none": "that isn't an invite Friday's site knows: paste the whole link you were sent",
    "limited": "too many wrong invites from here: try again in an hour",
}


def invite_in(pasted: str) -> str | None:
    """The invite in what was pasted: the link (…/join#…), Friday's own (friday://join?invite=…), or just the invite."""
    text = pasted.strip()
    found = re.search(r"[#?&]invite=([A-Za-z0-9_-]+)", text) or re.search(r"#([A-Za-z0-9_-]+)\s*$", text)
    token = found[1] if found else text
    return token if INVITE.fullmatch(token) else None


@command("update_test_invite", logged=False)
def update_test_invite(ctx: Ctx, inp: TestInviteInput) -> UpdateStatusOut:
    """Join as a test user with an invite (H233), opened from its link (friday://join) or pasted in Settings →
    Updates: the site swaps it, once, for this device's own key, kept here and sent with each look from then on."""
    if not feed_url() or not have():
        raise FieldError("invite", "this Friday doesn't look for updates, so it can't be a test user")
    token = invite_in(inp.invite)
    if token is None:
        raise FieldError("invite", "paste the whole invite link you were sent: it ends in # and the invite")
    try:
        got = net.join(site(), token, this_device(), version=have(), had=test_key(ctx.conn, ctx.user_id))
    except net.InviteError as refused:
        raise FieldError("invite", REFUSED.get(refused.state, REFUSED["none"])) from refused
    except net.UpdateError as wrong:
        raise FieldError("invite", str(wrong)) from wrong
    kv_set(ctx.conn, "update_test_user", {"key": got["key"], "name": got.get("name"), "known": True}, ctx.user_id)
    ctx.conn.commit()
    return look_now(ctx)


@command("update_test_leave", logged=False)
def update_test_leave(ctx: Ctx, inp: Empty) -> UpdateStatusOut:
    """Stop being a test user: the code is forgotten, and from now on you're offered only everyone's versions. Its
    newest is offered in place of yours, whose number can be higher, unless it couldn't open your data."""
    notes = kv_get(ctx.conn, "update_notes", {}, ctx.user_id)
    newer = [v for v in kv_get(ctx.conn, "update_newer", [], ctx.user_id) if not notes.get(v, {}).get("test")]
    kv_set(ctx.conn, "update_test_user", None, ctx.user_id)
    kv_set(ctx.conn, "update_newer", newer, ctx.user_id)  # the test users' version isn't offered now, even before
    ctx.conn.commit()  # the look below answers
    theirs = {v for v, entry in notes.items() if entry.get("test")}
    dont_put_in(run_for(ctx.conn), theirs)
    throw_away(theirs.__contains__)
    return look_now(ctx) if feed_url() and have() else status(ctx)


def dont_put_in(run: Run, versions: set[str]) -> None:
    """None of these goes in: a download of one stops, and one that waits is forgotten (23 Dec, the audit: "You keep the
    version you have", and the test version went in the next time Friday started). The Mac app is told by the page."""
    with LOCK:
        if run.version in versions and run.state in ("downloading", "ready"):
            if run.stop is not None:
                run.stop.set()
            run.state, run.staged = "idle", None
    if linux_app.waiting_version() in versions:
        linux_app.forget_waiting()


UNUSED = ".unused-"  # beside the versions unpacked: those on their way out
UNPACKED = re.compile(rf"(?:{re.escape(UNUSED)})?\d+(?:\.\d+){{2,3}}")  # a version's folder here, and nothing else's


def throw_away(unwanted: Callable[[str], bool]) -> None:
    """The versions unpacked here that aren't to go in leave the disk, so nobody who was given one can put it in: the
    Mac app, told "when you quit", hears of a change only from the page that told it (24 Dec, the user's answer: someone
    removed as a test user still got the test version that waited). Each moved aside in an instant, so what's found in
    its place is all of it or nothing, then dropped beside your work: it's a gigabyte."""
    folder = staging_folder()
    try:
        there = [found for found in folder.iterdir() if UNPACKED.fullmatch(found.name) and unwanted(found.name)]
    except OSError:
        return
    aside = []
    for found in there:
        gone = found if found.name.startswith(UNUSED) else found.with_name(f"{UNUSED}{found.name}")
        try:
            if gone != found:
                shutil.rmtree(gone, ignore_errors=True)  # one a Friday that stopped here had left
                found.rename(gone)
        except OSError as wrong:
            log.info("%s, which isn't to go in, stays: %s", found, wrong)
            continue
        aside.append(gone)
    if aside:
        threading.Thread(
            target=lambda: [shutil.rmtree(gone, ignore_errors=True) for gone in aside],
            name="update-unused",
            daemon=True,
        ).start()


@command("update_later", logged=False)
def update_later(ctx: Ctx, inp: Empty) -> UpdateStatusOut:
    """Put the newest version off until the same time tomorrow (H209); a newer one than it asks at once."""
    if newer := offered(ctx.conn, ctx.user_id):  # not one put back here, which isn't offered again
        later = {"version": newer[0]["version"], "until": ctx.now_utc + DAY_MIN}
        kv_set(ctx.conn, "update_later", later, ctx.user_id)
    return status(ctx)


@command("update_start", logged=False)
def update_start(ctx: Ctx, inp: Empty) -> UpdateStatusOut:
    """Download the newest version, check it and unpack it; the Mac app then swaps it in, right away or when you
    quit, as Settings says (H146). Returns at once; `update_status` gives its progress."""
    run = run_for(ctx.conn)
    newer = offered(ctx.conn, ctx.user_id)
    if not newer:
        raise FieldError("updates", "there's no newer version to download")
    if why := cant_replace():
        raise FieldError("updates", why)
    with LOCK:  # pressed in two windows at once: one download
        begin = run.state not in ("downloading", "ready")
        if begin:
            run.state, run.progress, run.message, run.stop = "downloading", 0.0, None, threading.Event()
            run.version = newer[0]["version"]
    if begin:
        in_background(ctx, run, "download")
    return status(ctx)


@command("update_install", logged=False)
def update_install(ctx: Ctx, inp: Empty) -> UpdateStatusOut:
    """Friday for Linux: put the downloaded version in, as Settings → Updates says (H146): right away, Friday restarts
    on it in a few seconds; otherwise it goes in the next time Friday starts (when you next log in). Friday does this
    by itself once a version is downloaded; asked again, it follows what Settings says now. The Mac app puts its own
    in (Updater.swift)."""
    run = run_for(ctx.conn)
    if not linux_app.is_linux_app():
        raise FieldError("updates", "the Mac app puts a new version in itself")
    now = restarts_now(ctx.conn, ctx.user_id)
    with LOCK:
        if run.state != "ready" or not run.staged:
            raise FieldError("updates", "there's no downloaded version to put in: press Update first")
        if not linux_app.install(run.staged, now):
            run.state, run.staged = "failed", None
            run.message = f"{NOT_WHOLE[0].upper()}{NOT_WHOLE[1:]}."
    return status(ctx)


@command("update_stop", logged=False)
def update_stop(ctx: Ctx, inp: Empty) -> UpdateStatusOut:
    """Stop a download that's going on, at once; nothing is changed: one being unpacked is thrown away after."""
    run = run_for(ctx.conn)
    with LOCK:
        if run.state == "downloading" and run.stop is not None:
            run.stop.set()
            run.state, run.message = "idle", "Stopped. Nothing was changed."
    return status(ctx)


@command("whats_new_seen", logged=False)
def whats_new_seen(ctx: Ctx, inp: Empty) -> UpdateStatusOut:
    """You've read what changed in this version: it isn't shown again."""
    if have():
        kv_set(ctx.conn, "update_seen", have(), ctx.user_id)
    return status(ctx)
