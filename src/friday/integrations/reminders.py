"""Apple Reminders (C96, your choice: both ways; C100), the one integration on the Mac itself: no account, no token,
nothing over the internet. Friday's Mac app reads your open reminders through EventKit (Mac/Sources/RemindersBridge)
once you connect it here, and posts them (`reminders_sync`); they go through the same shared sync as Todoist's.
The other way, done or opened again in Friday waits in the outbox like any integration's, but the Mac app is what
sends it: it asks for them (`reminder_writes`), ticks the reminder in Reminders, and says so (`reminder_written`).

A reminder's due date is its deadline (Reminders keeps one date); a whole-day one is due by the end of its day.

Which lists come in (13 Nov, a client's Shopping List came in as tasks to plan): every list has a switch in the box,
all on, a new list on (`config["lists"]`, as Notion's). A list is known by EventKit's calendarIdentifier, which stays
when you rename it; one that comes back under a new id (iCloud rebuilt its copy) keeps the choice made for its name.
Your answer: a list switched off takes its to-dos out of Friday at once (they stay in Reminders, nothing is ticked),
and so does one moved there in Reminders; switched on again, they come back as Reminders has them."""

import dataclasses
import json
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, ClassVar, Literal

from friday.integrations.base import Caps, Remote, Transport

# what the Mac app last sent: {"at": …, "lists": […], "reminders": […]}, and "away", the lists that have gone from the
# Mac since, each with the reminders last seen open in it (`with_away`)
KV = "mac_reminders"


@dataclass(frozen=True)
class MacList:
    """One of your lists in Reminders, as the box shows it."""

    id: str  # EventKit's calendarIdentifier; its title, from a Mac app that didn't send ids
    name: str
    team: bool = False


def list_of(r: dict[str, Any]) -> str:
    """The list a reminder is in: its id, or its title from a Mac app that didn't send ids."""
    return str(r.get("list_id") or r.get("list") or "")


class Reminders:
    kind: ClassVar[str] = "reminders"
    name: ClassVar[str] = "Apple Reminders"
    caps: ClassVar[Caps] = Caps(two_way=True, lengths=False, kind="Task", on_mac=True, lists=True, off_removes=True)
    kv: ClassVar[str] = KV

    def __init__(self, token: str = "", config: dict[str, Any] | None = None, transport: Transport = None):
        self.sent: dict[str, Any] | None = None  # filled by `load`: the Mac app's last reading
        self.chosen: dict[str, bool] = dict((config or {}).get("lists") or {})
        self.names: dict[str, str] = dict((config or {}).get("list_names") or {})  # a choice's list, by its title

    def load(self, conn: sqlite3.Connection, user_id: int) -> None:
        found = conn.execute("SELECT value FROM kv WHERE user_id = ? AND key = ?", [user_id, self.kv]).fetchone()
        self.sent = json.loads(found[0]) if found else None

    def check(self) -> str:
        return f"this Mac's {self.name.removeprefix('Apple ')}"

    def read(self) -> list[Remote]:
        """The open reminders the Mac app last sent; none yet when it hasn't (so nothing is taken as done)."""
        if self.sent is None:
            raise WaitingForMac
        reading = self.reading()
        return [self.remote(r) for r in self.open() if reading(list_of(r))]

    def open(self) -> list[dict[str, Any]]:
        return [r for r in (self.sent or {}).get("reminders", []) if not r.get("completed")]

    def lists(self) -> list[MacList]:
        """Your lists as the Mac app last sent them; none before it has (or from a Mac app that didn't send them)."""
        sent = (self.sent or {}).get("lists") or []
        return [MacList(str(x), str(x)) if isinstance(x, str) else MacList(str(x["id"]), str(x.get("title") or ""))
                for x in sent]  # fmt: skip

    def on(self, t: MacList, here: set[str] | None = None) -> bool:
        """Read now: as you switched it; one you haven't, on, unless a list of that name you switched is gone (the
        same list under a new id). `here`: the ids of the lists there now."""
        if t.id in self.chosen:
            return self.chosen[t.id]
        here = here if here is not None else {x.id for x in self.lists()}
        gone = [i for i, name in self.names.items() if name == t.name and i not in here and i in self.chosen]
        same = [self.chosen[i] for i in gone]
        return same[-1] if same else True

    def reading(self) -> Callable[[str], bool]:
        """Whether a list (by id) is read now; every one, for Things, whose lists are views (Today, Upcoming) a to-do
        moves between by itself."""
        if not self.caps.lists:
            return lambda _: True
        lists = self.lists()
        here = {t.id for t in lists}
        on = {t.id: self.on(t, here) for t in lists}
        return lambda list_id: on.get(list_id, self.chosen.get(list_id, True))

    def members(self, list_id: str) -> set[str]:
        """The open to-dos in one of its lists, by id (Reminders' ids don't carry their list, as Notion's do)."""
        return {str(r["id"]) for r in self.open() if list_of(r) == list_id}

    def held_back(self) -> set[str]:
        """Open in Reminders, in a list switched off, or last seen open in one that's gone from the Mac for now: not
        done, only not in Friday."""
        reading = self.reading()
        away = {str(r["id"]) for x in (self.sent or {}).get("away", []) for r in x["reminders"]}
        return {str(r["id"]) for r in self.open() if not reading(list_of(r))} | away

    @staticmethod
    def remote(r: dict[str, Any]) -> Remote:
        return remote(r)

    def write(self, external_id: str, op: Literal["done", "reopen"]) -> None:
        raise AssertionError("the Mac app sends Reminders' changes (reminder_writes), not the server")


def titles(sent: dict[str, Any]) -> dict[str, str]:
    """A reading's lists by id, with their titles (the title for both, from a Mac app that sent no ids)."""
    return {x if isinstance(x, str) else str(x["id"]): x if isinstance(x, str) else str(x.get("title") or "")
            for x in sent.get("lists") or []}  # fmt: skip


def with_away(before: dict[str, Any], now: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, str]]:
    """The Mac app's new reading, with the lists that have left the Mac kept as away: signed out of iCloud, or
    Reminders switched off there, a list goes with everything in it, and its to-dos aren't done (23 Dec, the audit:
    one empty reading marked every one done, for good). None when every list is gone: that says nothing at all. And an
    account added to the Mac again gives its lists and reminders new ids: each reminder's new id by its old one."""
    was, here = titles(before), titles(now)
    gone = [x for x in before.get("away") or [] if x["id"] not in here]
    open_before = [r for r in before.get("reminders") or [] if not r.get("completed")]
    for i, title in was.items():
        if i not in here:
            gone.append({"id": i, "title": title, "reminders": [r for r in open_before if list_of(r) == i]})
    if not here and not now["reminders"] and gone:
        return None, {}
    away: list[dict[str, Any]] = []
    ids: dict[str, str] = {}
    open_now = {str(r["id"]) for r in now["reminders"]}
    for x in gone:
        back = [i for i, title in here.items() if title == x["title"] and i not in was]
        if len(back) == 1:
            ids |= same_ones(x["reminders"], [r for r in now["reminders"] if list_of(r) == back[0]])
            continue
        left = [r for r in x["reminders"] if str(r["id"]) not in open_now]  # one moved to another list is there
        if left:
            away.append(x | {"reminders": left})
    return now | ({"away": away} if away else {}), ids


def same_ones(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> dict[str, str]:
    """The reminders of a list that came back under other ids: the only one with its title and due on both sides."""
    same: dict[tuple[str, str], tuple[list[str], list[str]]] = {}
    for side, found in enumerate((old, new)):
        for r in found:
            key = (str(r.get("title") or ""), str(r.get("due") or ""))
            same.setdefault(key, ([], []))[side].append(str(r["id"]))
    return {a[0]: b[0] for a, b in same.values() if len(a) == len(b) == 1 and a[0] != b[0]}


class WaitingForMac(Exception):
    """Connected, but the Mac app hasn't sent your reminders yet (it asks macOS first)."""


class Things(Reminders):
    """Things 3 (C96, your choice: both ways; C108), read and ticked by Friday's Mac app through Things' AppleScript
    (Mac/Sources/ThingsBridge.swift), as Reminders is through EventKit: its Inbox, Today, Anytime and Upcoming, not
    Someday. A Things deadline is the deadline; a "When" date alone is the day you meant to do it, soft (C97: follow
    the service, as Todoist's due beside its deadline)."""

    kind: ClassVar[str] = "things"
    name: ClassVar[str] = "Things"
    caps: ClassVar[Caps] = Caps(two_way=True, lengths=False, kind="Task", on_mac=True)
    kv: ClassVar[str] = "mac_things"

    @staticmethod
    def remote(r: dict[str, Any]) -> Remote:
        made = remote(r, where="Things")
        if made.due or not r.get("when"):
            return made
        return dataclasses.replace(made, due=str(r["when"])[:16], firm=False)


OFFSET = re.compile(r"T.*(Z|[+-]\d\d:\d\d)$")  # a time that says whose it is: read on your clock (sync.local_due)


def remote(r: dict[str, Any], where: str = "Reminders") -> Remote:
    due = r.get("due") or None
    notes = str(r.get("notes") or "")
    place = str(r.get("list") or "")
    return Remote(
        external_id=str(r["id"]),
        title=str(r.get("title") or "Untitled reminder").strip(),
        due=(due if OFFSET.search(due) else due[:16]) if due else None,
        notes=(f"{notes}\n\nIn {where}: {place}" if place else notes).strip(),
        url=r.get("url") or None,
        done=bool(r.get("completed")),
        firm=True,
    )
