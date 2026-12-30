"""What the status line says of changes to your events that aren't on their calendar yet: those it refused, and those
that have waited a while for it (commands/eventwrites.py sends them)."""

import re
import sqlite3
from typing import Any

from friday.commands.places import SENT_HERE
from friday.core import linux_app
from friday.core.db import one, rows
from friday.core.numbers import in_order
from friday.core.plain import OFFLINE, SIGN_IN_GONE
from friday.core.time import format_utc
from friday.planner.hidden import MAX_TRIES, calendar_named
from friday.planner.store import event_links, kv_get, links_here

NEEDS_OK = "needs Google's OK"  # kept as a waiting change's error: the job asks for that by account (server/jobs.py)
QUIET_MIN = 5  # a moment without Wi-Fi is nothing to say
DELETES = ("delete", "delete_from")
# What to do for a change the Mac app hasn't asked for: closed, not allowed, or its calendars not sent to Friday
FOR_THE_MAC = (
    "Open the Friday app. If it's open, let it use Calendars in System Settings → Privacy & Security, or switch on "
    '"Send this Mac\'s calendars to Friday" in its settings.'
)
FOR_LINUX = "Friday goes on trying. If it stays here, check that calendar's account in the computer's settings."
# As `plain` has said what passes by itself, in the errors kept by a Friday from before (`passed_by_itself`)
PASSED = re.compile(
    r"didn't answer in time|couldn't be reached|asked Friday to slow down|had a problem on its side|"
    r"Friday's access \(401\)|ServerNotFoundError|TransportError|IncompleteRead|BadStatusLine",
)
NO_ANSWER = re.compile(r"couldn't be reached|TransportError|ServerNotFoundError")


def passed_by_itself(error: str | None) -> bool:
    """Whether a kept error was of the kind that passes (`plain.passing`), told from its words."""
    return bool(error) and any(kind.search(error or "") for kind in (PASSED, OFFLINE, SIGN_IN_GONE))


def mac_calendar_ids(conn: sqlite3.Connection, user_id: int) -> set[str]:
    """The Mac's calendars a new event may be made on."""
    return {c["id"] for c in kv_get(conn, "mac_calendars", [], user_id) if c.get("writable")}


def for_google(conn: sqlite3.Connection, user_id: int) -> list[dict[str, Any]]:
    """The changes not on Google yet, oldest first, those given up too, each with its event's `title`. The Mac app
    makes the rest (`mac.mac_writes`): changes to the Mac's events, and new ones for its calendars. One to an event
    deleted before it was ever made there isn't Google's yet: it waits, and is made if you bring the event back (23
    Dec, the audit: added, deleted within the minute and brought back, it was nowhere but in Friday). One that may have
    been made, its answer lost, is asked again: found, it's deleted there."""
    links, mac = links_here(conn, user_id), mac_calendar_ids(conn, user_id)
    out = []
    for job in rows(
        conn,
        "SELECT w.*, i.title, i.status FROM event_writes w LEFT JOIN items i ON i.id = w.item_id "
        f"WHERE w.user_id = ? AND w.done_utc IS NULL AND {SENT_HERE} ORDER BY {in_order('w')}",
        [user_id],
    ):
        link = links.get(job["item_id"])
        if link.kind == "mac" if link is not None else job["calendar_id"] in mac:
            continue
        gone = job["status"] not in ("todo", None) and not job["taken_utc"]
        if link is None and job["op"] in ("save", "move") and gone:
            continue
        out.append(job)
    return out


def went_through_since(conn: sqlite3.Connection, job: dict[str, Any]) -> bool:
    """Whether a later change to the same event reached its calendar: that sent the event as it was then."""
    later = (
        f"SELECT 1 FROM event_writes w, event_writes job WHERE w.item_id = job.item_id AND job.id = ? "
        f"AND ({in_order('w')}) > ({in_order('job')}) AND w.op != 'repeat' AND w.done_utc IS NOT NULL LIMIT 1"
    )
    return one(conn, later, [job["id"]]) is not None


def still_wanted(job: dict[str, Any]) -> bool:
    """A delete of an event that's gone here, or a change to one that isn't (one gone has nothing left to save)."""
    return (job["op"] in DELETES) == (job["status"] != "todo")


def failed_writes(conn: sqlite3.Connection, user_id: int = 1) -> list[str]:
    """The changes Friday gave up on, the last three: what the calendar said, and what to do."""
    found = rows(
        conn,
        "SELECT w.id, w.item_id, w.op, w.calendar_id, w.error, i.title, i.status FROM event_writes w "
        "JOIN items i ON i.id = w.item_id WHERE w.user_id = ? AND w.done_utc IS NULL AND w.tries >= ? "
        f"AND {SENT_HERE} ORDER BY {in_order('w')}",
        [user_id, MAX_TRIES],
    )[::-1]
    links = event_links(conn, user_id)
    said = []
    for job in [j for j in found if still_wanted(j) and not went_through_since(conn, j)][:3]:
        link = links.get(job["item_id"])
        where = "your calendar" if link is not None and link.kind == "mac" else "Google"
        said.append(f"{couldnt(conn, user_id, job, where)}: {as_reason(job['error'])} {what_now(job)}")
    return said


def couldnt(conn: sqlite3.Connection, user_id: int, job: dict[str, Any], where: str) -> str:
    title = job["title"]
    if job["op"] in DELETES:
        return f"Couldn't delete {title} from {where}"
    if job["op"] != "move":
        return f"Couldn't save {title} to {where}"
    to = job["calendar_id"]
    return (
        f"Couldn't move {title} to {calendar_named(conn, user_id, to)}" if to else f"Couldn't take {title} off {where}"
    )


def what_now(job: dict[str, Any]) -> str:
    if job["op"] in DELETES:
        return "Friday has stopped trying; delete it there too."
    if job["op"] == "move":
        return "Friday has stopped trying; choose its calendar again to try once more."
    return "Friday has stopped trying; change it again to try once more."


def as_reason(error: str | None) -> str:
    """An error as the end of a sentence, without the promise to try again that one kept before may make."""
    said = (error or "it didn't say why").replace("Friday tries again by itself; t", "T").strip()
    if said.startswith(("The ", "That ")):
        said = said[0].lower() + said[1:]
    return said if said.endswith((".", "!", "?")) else f"{said}."


def waiting_writes(conn: sqlite3.Connection, now_utc: int, user_id: int = 1) -> list[str]:
    """The changes Google has yet to take, tried and waiting some minutes: a line for each reason, in words; and the
    Mac's, which its app hasn't asked for (24 Dec, the audit: they waited for good without a word)."""
    before = format_utc(now_utc - QUIET_MIN)
    by_reason: dict[str, dict[int, str]] = {}
    for job in for_google(conn, user_id):
        waits = job["tries"] < MAX_TRIES and job["error"] and job["error"] != NEEDS_OK and job["queued_utc"] <= before
        if waits and still_wanted(job):
            by_reason.setdefault(job["error"], {})[job["item_id"]] = job["title"]
    said = [waiting_line(list(titles.values()), error) for error, titles in by_reason.items()]
    if left := {job["item_id"]: job["title"] for job in for_the_mac(conn, user_id) if left_alone(job, before)}:
        where = linux_app.computer_words("on this Mac's calendar")
        what_to_do = FOR_LINUX if linux_app.is_linux_app() else FOR_THE_MAC
        said.append(f"{whose_change(list(left.values()))}n't {where} yet. {what_to_do}")
    return said


def for_the_mac(conn: sqlite3.Connection, user_id: int) -> list[dict[str, Any]]:
    """The changes the Mac app is to make, as `mac.mac_writes` hands them out, each with its event's `title`."""
    links, mac = links_here(conn, user_id), mac_calendar_ids(conn, user_id)
    out = []
    for job in rows(
        conn,
        "SELECT w.*, i.title, i.status FROM event_writes w JOIN items i ON i.id = w.item_id "
        f"WHERE w.user_id = ? AND w.done_utc IS NULL AND {SENT_HERE} ORDER BY {in_order('w')}",
        [user_id],
    ):
        link = links.get(job["item_id"])
        if link is None:
            its = job["calendar_id"] in mac and job["op"] in ("save", "move")
        else:
            its = link.kind == "mac" and not (job["op"] == "move" and job["calendar_id"] == link.calendar_id)
        if its and still_wanted(job):
            out.append(job)
    return out


def left_alone(job: dict[str, Any], before: str) -> bool:
    """Whether a change has waited since `before` with nothing tried: one refused is asked again by itself
    (`failed_writes` once it's given up), and one just taken is being made."""
    return not job["error"] and not job["tries"] and max(job["queued_utc"], job["taken_utc"] or "") <= before


def waiting_line(titles: list[str], error: str) -> str:
    why = why_waiting(error, "them" if len(titles) > 1 else "it")
    return f"{whose_change(titles)}n't in Google yet: {why}"


def whose_change(titles: list[str]) -> str:
    """ "Your change to Dentist is", "Your changes to Dentist and 2 more are"."""
    if len(titles) == 1:
        return f"Your change to {titles[0]} is"
    return f"Your changes to {titles[0]} and {len(titles) - 1} more are"


def why_waiting(error: str, them: str) -> str:
    """What keeps `them` from Google, and what sends them after all."""
    again = "Connect it again in Settings → Integrations and Friday sends"
    if OFFLINE.search(error) or NO_ANSWER.search(error):
        return f"Friday can't reach the internet. It sends {them} once you're back online."
    if SIGN_IN_GONE.search(error):
        return f"Google wants you to sign in again. {again} {them}."
    return as_reason(error)
