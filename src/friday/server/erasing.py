"""All that Friday keeps on this device, gone (27 Dec, the user: "if u remove a phone why would u want anythign to be on
it"). You removed the device on another of yours (server/link.py), and the others have your whole week still. What's
left is a Friday set up a moment ago, and who removed it, for its page to say.

As when you go back to a backup (commands/restoring.py), nothing else of Friday's runs meanwhile, and it's one write of
SQLite's: cut off at any moment, all is as it was, and it's done again. Then the files beside the database go: its
backups, its log, and the keys to your accounts. Your own `friday.toml` isn't Friday's to delete, and nothing changes
in the calendars and to-do apps it was connected to."""

import logging
import shutil
import sqlite3
from pathlib import Path

from friday.commands.restoring import attached, tables
from friday.core import among, numbers
from friday.core.paths import secrets_path
from friday.core.time import device_zone
from friday.devices.changes import Step
from friday.server.app import Services
from friday.server.first_setup import BEDTIME, MARGIN_MIN, WAKE, initialize

FRESH = "fresh.db"
# What Friday puts beside its database: a folder may have been yours before Friday was told to use it
BESIDE = ("backups", "copy", "snapshots", "secrets.json", "vapid_private.pem", "linux-calendars.json")


def erase(services: Services, by: str) -> None:
    """`by`: what the device you removed it on is called."""
    folder = services.db_path.parent
    clear(folder)
    try:
        initialize(folder / FRESH, device_zone() or "UTC", BEDTIME, WAKE, MARGIN_MIN)
        with services.alone("erased"), services.connection() as conn:
            begun_anew(conn, folder / FRESH, by)
    finally:
        clear(folder)
    for name in BESIDE:
        gone(folder / name)
    gone(secrets_path())
    empty_logs(folder / "logs")
    services.hub.publish("erased")


def clear(folder: Path) -> None:
    for left in folder.glob(f"{FRESH}*"):
        left.unlink()


def begun_anew(conn: sqlite3.Connection, fresh: Path, by: str) -> None:
    with attached(conn, fresh):
        Step(conn).forget()  # else each row that goes would be noted for the others
        for table in tables(conn):
            conn.execute(f"DELETE FROM main.{table}")
            conn.execute(f"INSERT INTO main.{table} SELECT * FROM old.{table}")
        numbers.begin(conn)
        among.put(conn, among.REMOVED, by)
    conn.execute("VACUUM")  # what was in the rows is in the file until then
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def gone(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def empty_logs(folder: Path) -> None:
    """The log Friday is writing now is emptied, the ones before it go."""
    writing = {getattr(h, "baseFilename", None) for h in logging.getLogger("friday").handlers}
    for log in folder.glob("*"):
        if str(log) in writing:
            log.write_text("")
        else:
            gone(log)
