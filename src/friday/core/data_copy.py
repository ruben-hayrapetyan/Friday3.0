"""Your data as it was before an update (24 Dec, the user's answer, on Linux; 25 Dec, on a Mac). An update that doesn't
start is put back, by Linux/start.sh or by the Mac app (Mac/Sources/Comeback.swift), but the data had been changed for
it by then, and the version before ran on that. So a copy is kept from just before a new version first starts, and
brought back with the version before; what was done in between is lost, which Settings → Updates says
(commands/updates.py).

Either runs this with the Python of the version before, the one that would run again, while no Friday does:

    python -m friday.core.data_copy copy VERSION    before VERSION's first start
    python -m friday.core.data_copy back VERSION    after its second that didn't come up
    python -m friday.core.data_copy drop VERSION    once it has (the Mac app; on Linux the server does)

In the data folder:
    before-update/   until the new version has come up: `friday.db` and the files beside it as they were, `note` (which
                     version, and when) and `newer/`, empty
    put-back/        afterwards: `note`, and what the new version left in `newer/`, for two weeks

Every step is a rename, or a second name for the same file, so a full disk stops none of it (`newer/` is made with the
copy, while there's room), and what a power cut leaves half done is gone on with at the next start. A copy that can't
be made is said in the journal and the update goes in without: put back then, it finds the data as it was left."""

import contextlib
import json
import os
import shutil
import sqlite3
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from friday.core.paths import data_dir

COPY, BACK = "before-update", "put-back"
DATABASE, NOTE, NEWER = "friday.db", "note", "newer"
SIDES = ("-wal", "-shm")  # what SQLite keeps beside a database: the last changes may be in the first alone
NOT_KEPT = ("fridayd.log", DATABASE)  # its log, and the database's own, which SQLite copies
KEPT_S = 14 * 24 * 60 * 60  # what an update that was put back had left: as long as the nightly backups


class Note(NamedTuple):
    version: str
    made: int  # Unix time


def note_in(folder: Path) -> Note | None:
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        found = json.loads((folder / NOTE).read_text())
        return Note(str(found["version"]), int(found["made"]))
    return None


def copy(data: Path, version: str) -> None:
    """The data as it is now, kept for when `version`, about to start for the first time, doesn't come up. Raises
    OSError or sqlite3.Error when it can't be; then there is none, not even an older one."""
    settle(data)
    clear(data / COPY)
    part = data / f".{COPY}.new"  # it's a copy once it's whole
    clear(part)
    if not (data / DATABASE).is_file():
        return
    try:
        (part / NEWER).mkdir(parents=True)
        part.chmod(0o700)
        room_for(data)
        copy_database(data / DATABASE, part / DATABASE)
        for found in data.iterdir():
            if found.is_file() and not found.name.startswith((".", *NOT_KEPT)):
                shutil.copy2(found, part / found.name)
        (part / NOTE).write_text(json.dumps({"version": version, "made": int(time.time())}))
        for made in (*(f for f in part.iterdir() if f.is_file()), part):
            on_disk(made)
        part.rename(data / COPY)
        on_disk(data)
    except (OSError, sqlite3.Error):
        clear(part)
        raise


def room_for(data: Path) -> None:
    """A copy that filled the disk would keep the new version from starting."""
    size = sum(f.stat().st_size for f in data.glob(f"{DATABASE}*"))
    if shutil.disk_usage(data).free < 2 * size:
        raise OSError("this computer's disk is full")


def copy_database(live: Path, to: Path) -> None:
    source, made = sqlite3.connect(live, timeout=30), sqlite3.connect(to)
    try:
        source.backup(made)
    finally:
        made.close()
        source.close()


def back(data: Path, version: str) -> bool:
    """The data as it was before `version` first started, put where it was; what's there now is set aside. Whether it's
    back: again, too, once it is. Only the copy made for `version` ever is, not one an update before had left."""
    kept = data / COPY
    note = note_in(kept)
    if note is None or note.version != version:
        done = note_in(data / BACK)
        return done is not None and done.version == version
    if (kept / DATABASE).exists():
        swap(data / DATABASE, kept)
    for found in kept.iterdir():
        if found.is_file() and found.name != NOTE:
            with contextlib.suppress(OSError):  # the database is back: the rest follows where it can
                swap(data / found.name, kept)
    done_with(data)
    return True


def swap(now: Path, kept: Path) -> None:
    """The copy of `now` in its place, what was there set aside. It's never gone in between: it has two names, then the
    copy takes one. The database's last changes go with it: left beside the copy, SQLite would write them into that."""
    aside = kept / NEWER / now.name
    try:
        if now.exists() and not aside.exists():
            try:
                os.link(now, aside)
            except OSError:  # a disk where a file has one name only
                now.rename(aside)
        for side in SIDES:
            beside = now.with_name(now.name + side)
            if beside.exists():
                beside.replace(aside.with_name(aside.name + side))
        (kept / now.name).replace(now)
    except OSError:
        undo(now, aside)
        raise


def undo(now: Path, aside: Path) -> None:
    """What `swap` had set aside, back where it was."""
    if not aside.exists():
        return
    for side in SIDES:
        moved = aside.with_name(aside.name + side)
        if moved.exists():
            moved.replace(now.with_name(now.name + side))
    if now.exists():
        aside.unlink()
    else:
        aside.rename(now)


def done_with(data: Path) -> None:
    clear(data / BACK)  # what an update before had left
    (data / COPY).rename(data / BACK)
    on_disk(data)


def settle(data: Path) -> None:
    """What a power cut left of putting it back, when Friday was then installed anew rather than started: gone on with
    once the copy was in its place, else undone."""
    kept = data / COPY
    if not (kept / NEWER / DATABASE).exists():
        return
    if (kept / DATABASE).exists():
        undo(data / DATABASE, kept / NEWER / DATABASE)
    else:
        done_with(data)


def drop(data: Path) -> None:
    """The new version has come up: the copy is never brought back over what's done from now on. Nor is what an update
    that was put back had left kept for ever; its note stays, since Settings goes by it."""
    settle(data)
    clear(data / COPY)
    left = data / BACK / NEWER
    with contextlib.suppress(OSError):
        if time.time() - left.stat().st_mtime > KEPT_S:
            clear(left)


def clear(folder: Path) -> None:
    """Gone in one step, for whoever reads it, then dropped."""
    gone = folder.with_name(f".{folder.name.lstrip('.')}.gone")
    shutil.rmtree(gone, ignore_errors=True)
    with contextlib.suppress(FileNotFoundError):
        folder.rename(gone)
    shutil.rmtree(gone, ignore_errors=True)


def on_disk(place: Path) -> None:
    """Written down for good, not only soon."""
    handle = os.open(place, os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


def main(what: str, version: str) -> int:
    data = data_dir()
    try:
        if what == "copy":
            copy(data, version)
            return 0
        if what == "drop":
            drop(data)
            return 0
        if not back(data, version):
            print(f"friday: there's no copy of your data from before {version}: it stays as it is", file=sys.stderr)
            return 1
    except (OSError, sqlite3.Error) as wrong:
        made = what == "copy"
        failed = "no copy of your data was made" if made else "your data couldn't be put back as it was"
        print(f"friday: {failed} before {version}: {wrong}", file=sys.stderr)
        return 1
    note = note_in(data / BACK)
    when = datetime.fromtimestamp(note.made, UTC).astimezone().strftime("%B %-d at %-I:%M %p") if note else ""
    print(f"friday: your data is as it was on {when}; what came after is in {data / BACK / NEWER}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
