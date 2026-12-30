"""What this Friday tells your other devices, what it hears from them, and which of them plans (25 Dec, change 1). The
letters are written and read here; server/post.py and, in a page, web/src/page/post.ts seal them, and leave and fetch
them at the postbox (devices/postbox.py).

Any device can plan, so one does for all: the one you changed something on last. The others take its plan, so all show
the same week; one that hears no plan in `WAIT_S` makes its own, and passes that on. A plan says which week it was made
for (`Step.digest`): one for a week this device doesn't have, or no longer has, isn't taken.

Your devices share a secret of 256 bits, which the postbox never has: their address there and the key to their letters
are both made of it. A new device is given it in an invitation, sealed in turn by nine words that you read off one
device and type on the other.

One you remove, or that leaves, has that secret still, so the others go on with another (27 Dec). The last letter of
their box says who's gone, and has the new secret sealed for each of the rest by a key of its own (`goodbye`). Each
reads it when it next hears: the one you removed has all that's yours erased, one that left goes on by itself, and the
rest tell each other everything anew where the new secret leads (`moved`)."""

import hmac
import json
import re
import secrets
import sqlite3
import time
import zlib
from collections.abc import Callable, Sequence
from typing import Any, NamedTuple

from friday.commands.brought import tell_brought
from friday.commands.cards import answers_heard, answers_told, tags_heard, tell_cards
from friday.commands.kinds import without_removed
from friday.commands.places import (
    events_elsewhere,
    events_read_here,
    events_told,
    made_there,
    news,
    own_to_send,
    read_afresh,
    taken_over,
    tell,
    told_apart,
)
from friday.commands.registry import bump_generation
from friday.commands.settings import loosened_too, plan_wanted
from friday.commands.taken_back import calendars_told, found_again, on_its_way, told_too
from friday.commands.telling import done_elsewhere, tell_done_elsewhere
from friday.core import among, numbers
from friday.core.among import DEVICES, PUBLIC
from friday.core.db import joined, one, rows
from friday.core.items import FieldError
from friday.core.problems import note
from friday.core.settings import DEFAULTS, to_json
from friday.core.time import format_utc
from friday.devices.changes import TABLES, Said, Step
from friday.devices.renumber import anew, beside, naming, quick_to_find
from friday.devices.twins import as_one, one_of_each
from friday.devices.words import WORDS
from friday.planner.elsewhere import CALENDARS_OF
from friday.planner.service import plan_as_sent, take_plan
from friday.planner.store import area_names, current_plan, generation, kv_get, kv_set, load_settings
from friday.server.events import Hub
from friday.server.worker import Supervisor

VERSION = 1  # of a letter: one more whenever what's in it changes (devices/changes.TABLES), so an older Friday waits
MINE = "\x01"  # after the name of a tag that was here before this device joined
INVITED_S = 15 * 60  # as long as the postbox keeps an invitation
WAIT_S = 45.0  # a full plan takes up to half a minute on a phone
THEIR_OWN = {"zones", "pace_periods"}  # kept as rows, but settings: where you are, and your pace, are as theirs say
MANY = 200  # letters: then one with all there is takes their place
NOTHING: dict[str, Any] = {
    "sent": 0,  # up to where of what's said here (in_step.arrived)
    "generation": 0,  # the week's, as of then
    "plan": None, "made": [0, 0],  # the last plan told or taken: its number here, and when it was made and where
    "heard": 0, "born": None, "letters": 0,  # the last letter read, of which box, and how many are in it
}  # fmt: skip
ANEW: dict[str, Any] = {"born": None, "heard": 0, "sent": 0, "letters": MANY}  # everything is to be told again
LONG = 40  # letters of a device's name, at most
OVER = "Those words were used already, or their 15 minutes are over. Get new ones on the other device."


Told = list[tuple[str, Any]]  # events for this device's pages (server/events.py)


class Keys(NamedTuple):
    address: str  # what the postbox is asked with
    key: str  # what letters are sealed with


class Letter(NamedTuple):
    said: bytes
    upto: int  # it takes the place of the letters up to this one


class Invitation(NamedTuple):
    words: list[str]
    keys: Keys
    said: bytes


class Came(NamedTuple):
    again: bool  # whether to ask again at once
    last: dict[str, Any] | None = None  # the box's last letter, which is still to be acted on


class Goodbye(NamedTuple):
    """What the last letter of a box is written with."""

    keys: Keys
    after: int  # this device has read the box as far as that
    private: str
    secret: str  # the one the rest go on with
    rest: dict[str, str]  # by device, the public half of its pair
    letter: dict[str, Any]


class Newer(Exception):
    """A letter from a newer Friday than this one."""


def keys_of(secret: bytes) -> Keys:
    return Keys(*(hmac.digest(secret, what, "sha256").hex() for what in (b"friday address", b"friday key")))


def next_key(between: bytes) -> str:
    """What the next secret is sealed with, for the one device that works out `between` too (post.Between)."""
    return hmac.digest(between, b"friday next secret", "sha256").hex()


def keys_said(words: Sequence[str]) -> Keys:
    return keys_of(hmac.digest(b"friday words", " ".join(words).encode(), "sha256"))


def nine(typed: str) -> list[str]:
    """The nine words you typed, however you spaced them."""
    words = re.findall(r"[a-z]+", typed.lower())
    if odd := next((w for w in words if w not in WORDS), None):
        raise FieldError("words", f"“{odd}” isn't one of the words. Check it against the other device")
    if len(words) != 9:
        raise FieldError("words", f"That's {len(words)} words. There are nine")
    return words


def packed(message: dict[str, Any]) -> bytes:
    return zlib.compress(json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode())


def unpacked(sent: bytes) -> dict[str, Any]:
    return json.loads(zlib.decompress(sent))


def as_ever(tbl: str, key: str) -> Any:
    """A setting nobody has changed; None for what isn't one."""
    return to_json(key, DEFAULTS[key]) if tbl == "settings" and key in DEFAULTS else None


def now_ms() -> int:
    return int(time.time() * 1000)


class Link:
    def __init__(self, hub: Hub, supervisor: Supervisor | None, clock_ms: Callable[[], int] = now_ms,
                 user_id: int = 1) -> None:  # fmt: skip
        self.hub, self.supervisor, self.clock_ms, self.user_id = hub, supervisor, clock_ms, user_id
        self.going: dict[str, Any] = {}  # what's true once what's being sent has arrived
        self.invited: dict[str, str] | None = None  # the invitation you typed the words of, not yet accepted

    def state(self, conn: sqlite3.Connection) -> dict[str, Any]:
        return NOTHING | among.get(conn, among.POST, {})

    def keep(self, conn: sqlite3.Connection, **now: Any) -> None:
        among.put(conn, among.POST, self.state(conn) | now)

    def device(self, conn: sqlite3.Connection) -> int | None:
        return numbers.device(conn)

    def pair(self, conn: sqlite3.Connection) -> dict[str, str]:
        return among.get(conn, among.PAIR)

    def keys(self, conn: sqlite3.Connection) -> Keys | None:
        """None for a Friday that's one of none."""
        secret = among.get(conn, among.SECRET)
        return keys_of(bytes.fromhex(secret)) if secret else None

    # ---- beginning and joining ----

    def who(self, conn: sqlite3.Connection, device: str) -> str:
        """What the postbox knows a device by: nothing it could tell anything from."""
        return hmac.digest(bytes.fromhex(among.get(conn, among.SECRET)), f"friday device {device}".encode(),
                           "sha256").hex()[:16]  # fmt: skip

    def invite(self, conn: sqlite3.Connection, name: str, pair: Sequence[bytes] | None) -> Invitation:
        """Nine words for another device, and what's left at the postbox for whoever has them. The first time, this
        device is the first of them: from now on what it changes is noted, and all it has is there to tell."""
        with joined(conn):
            numbers.begin(conn)
            if (secret := among.get(conn, among.SECRET)) is None:
                assert pair is not None
                among.put(conn, among.SECRET, secret := secrets.token_hex(32))
                if among.get(conn, among.GROUP) is None:
                    among.put(conn, among.GROUP, secrets.token_hex(8))
                step = Step(conn, self.user_id)
                step.forget()  # what was said among others it has left since
                own_to_send(conn, step.device)
                tell(conn, self.user_id)
                tell_brought(conn, self.user_id)
                step.watch()
                self.call(conn, step.device, name)
                self.has_pair(conn, step.device, pair)
                step.say(self.clock_ms())
            mine = self.names(conn)[str(Step(conn, self.user_id).device)]
        words = [secrets.choice(WORDS) for _ in range(9)]
        said = {"secret": secret, "name": mine, "group": among.get(conn, among.GROUP)}
        return Invitation(words, keys_said(words), json.dumps(said).encode())

    def look(self, conn: sqlite3.Connection, said: bytes) -> dict[str, Any]:
        """The invitation the words you typed opened: whose it is, and how many to-dos are on this device already."""
        invited = json.loads(said)
        if self.devices(conn)["others"]:
            raise FieldError("words", "This device is in step with others already")
        self.invited = invited
        return {"name": invited["name"], **self.here_already(conn, self.was_there(conn, invited))}

    def was_there(self, conn: sqlite3.Connection, invited: dict[str, Any]) -> bool:
        """Whether this device was one of them before: what both have has one number then."""
        return among.get(conn, among.GROUP) == invited["group"]

    def here_already(self, conn: sqlite3.Connection, was_there: bool = False) -> dict[str, int]:
        """To-dos of yours still open, and events still to come: a repeat's times are one, and no routine is any. For
        one that `was_there`, those it has made since it left."""
        found = conn.execute(
            "SELECT when_kind = 'fixed' AS event, count(DISTINCT coalesce('s' || series_id, id)) AS n FROM items i "
            "WHERE user_id = ? AND status = 'todo' AND preset IS NOT 'Routine' AND (when_kind <> 'fixed' OR "
            "end_utc > ?) AND NOT (? AND EXISTS (SELECT 1 FROM in_step s WHERE (s.tbl, s.key) IN (VALUES "
            "('items', json_array(i.id)), ('series', json_array(i.series_id))))) GROUP BY 1",
            [self.user_id, format_utc(self.clock_ms() // 60_000), was_there])  # fmt: skip
        count = {r["event"]: r["n"] for r in found}
        return {"todos": count.get(0, 0), "events": count.get(1, 0)}

    def accepted(self) -> Keys:
        """Where the letters are that `join` takes."""
        if self.invited is None:
            raise FieldError("words", OVER)
        return keys_of(bytes.fromhex(self.invited["secret"]))

    def join(self, conn: sqlite3.Connection, born: str, letters: Sequence[tuple[int, bytes]], name: str,
             bring: bool, pair: Sequence[bytes]) -> None:  # fmt: skip
        """This device among those that wrote all this: their week and their settings, with what's on this one already
        when you `bring` it."""
        invited, messages = self.invited, [unpacked(one) for _, one in letters]
        if invited is None or not messages or any("gone" in message for message in messages):
            raise FieldError("words", OVER)
        if any(message["v"] > VERSION for message in messages):
            raise FieldError("words", "Your other device has a newer Friday. Update this one, then try again")
        with joined(conn), quick_to_find(conn):
            numbers.begin(conn)
            step, told = Step(conn, self.user_id), Told()
            step.forget()  # it may have asked for words of its own, which nobody typed
            among.put(conn, among.SECRET, invited["secret"])
            conn.execute("PRAGMA defer_foreign_keys = ON")
            if not self.was_there(conn, invited):
                anew(conn)  # both began at 1
                among.put(conn, among.GROUP, invited["group"])
            brought = self.taken_along(conn) if bring else []
            for table in TABLES:
                if not bring or TABLES[table].by_entry or table in THEIR_OWN:
                    step.clear(table)
            if not bring:
                read_afresh(conn, self.user_id)
            conn.execute(f"UPDATE areas SET name = name || '{MINE}'")  # two tags can't have one name, if only until
            # `one_of_each` has made them one
            for message in messages:
                step.hear([Said(*one) for one in message["said"]], self.clock_ms())
            for tbl, key, ours in brought:
                now = step.row(tbl, key)
                theirs = json.loads(now["value"]) if now else as_ever(tbl, json.loads(key)[0])
                step.write_row(tbl, key, {"value": json.dumps(beside(theirs, ours))})
            theirs, ours = events_elsewhere(conn, step.device, self.user_id), events_read_here(conn, self.user_id)
            stands = on_its_way(conn, ours.keys() - theirs.keys(), self.tz(conn), self.user_id)
            both = one_of_each(conn, lambda name: name.removesuffix(MINE), theirs, ours, stands, self.user_id)
            told_apart(conn, self.user_id)
            conn.execute("UPDATE areas SET name = replace(name, ?, '')", [MINE])
            bump_generation(conn, self.user_id)
            there = {"born": born, "heard": letters[-1][0], "letters": len(letters)}
            self.keep(conn, **NOTHING | {"generation": generation(conn, self.user_id)} | there)
            for message in messages:  # before this device has said anything itself: their plan is for their week
                if message.get("plan"):
                    self.plan_heard(conn, step, message["plan"], told)
            own_to_send(conn, step.device)
            told_too(conn, both, self.clock_ms() // 60_000, self.user_id)
            tell(conn, self.user_id)
            tell_brought(conn, self.user_id)
            tell_cards(conn, self.clock_ms() // 60_000, self.user_id)
            step.watch()
            brought = step.say(self.clock_ms())
            if brought:  # not in their plan, nor any of yours: it's planned, and the others told so
                bump_generation(conn, self.user_id)
            self.call(conn, step.device, name)
            self.has_pair(conn, step.device, pair)
            among.drop(conn, among.REMOVED)
            step.say(self.clock_ms())
        self.invited = None
        if self.supervisor is not None and (brought or self.state(conn)["plan"] is None):
            self.supervisor.request(0, reason="devices")
        self.tell_pages(told)

    def taken_along(self, conn: sqlite3.Connection) -> list[tuple[str, str, Any]]:
        """What of this device's settings and notes is about something it brings, and comes with it: a project's own
        rule, what you hold back from an event. The rest are theirs, once you join."""
        found = []
        for tbl in ("settings", "kv"):
            for r in rows(conn, f"SELECT key, value FROM {tbl} WHERE user_id = ?", [self.user_id]):
                if TABLES[tbl].keeps(r):
                    there = lambda of, n: one(conn, f"SELECT 1 FROM {of} WHERE id = ?", [n]) is not None  # noqa: E731
                    if (ours := naming(tbl, r["key"], json.loads(r["value"]), there)) is not None:
                        found.append((tbl, json.dumps([r["key"]]), ours))
        return found

    def call(self, conn: sqlite3.Connection, number: int, name: str) -> None:
        """This device by a name no other of yours has."""
        others = {n for k, n in self.names(conn).items() if k != str(number)}
        free = next(n for i in range(1, 100) if (n := name if i == 1 else f"{name} {i}") not in others)
        kv_set(conn, DEVICES, self.names(conn) | {str(number): free}, self.user_id)

    def has_pair(self, conn: sqlite3.Connection, number: int, pair: Sequence[bytes]) -> None:
        private, public = (half.hex() for half in pair)
        among.put(conn, among.PAIR, {"private": private, "public": public})
        kv_set(conn, PUBLIC, (kv_get(conn, PUBLIC, {}, self.user_id) or {}) | {str(number): public}, self.user_id)

    def rename(self, conn: sqlite3.Connection, device: str, name: str) -> None:
        if not (name := " ".join(name.split())[:LONG]):
            raise FieldError("name", "A device needs a name")
        with joined(conn):
            if self.names(conn).get(device, name) != name:  # one that's gone meanwhile has none
                self.call(conn, int(device), name)
        self.hub.publish("status.changed")

    def names(self, conn: sqlite3.Connection) -> dict[str, str]:
        """Your devices by number, as each is called on all of them."""
        return kv_get(conn, DEVICES, {}, self.user_id) or {}

    def devices(self, conn: sqlite3.Connection) -> dict[str, Any]:
        """For Settings → Devices: whether this one is in step with any, and which the others are."""
        names, mine = self.names(conn), str(numbers.device(conn))
        others = [{"id": number, "name": names[number]} for number in sorted(names, key=int) if number != mine]
        return {"joined": self.keys(conn) is not None, "id": mine if mine in names else None, "here": names.get(mine),
                "others": others}  # fmt: skip

    # ---- one that's gone ----

    def goodbye(self, conn: sqlite3.Connection, device: str, erase: bool) -> Goodbye | None:
        """The last letter of this box, for `device` to be gone: you removed it, and it's to `erase` all it has; or it's
        this one, which leaves, and tells the others all it knows of. None when it's gone already."""
        keys, names = self.keys(conn), self.names(conn)
        if keys is None or device not in names:
            return None
        step, public = Step(conn, self.user_id), kv_get(conn, PUBLIC, {}, self.user_id) or {}
        mine = among.get(conn, among.PAIR)
        letter = {"v": VERSION, "device": step.device, "said": [] if erase else step.everything(), "plans": not erase,
                  "whole": False, "gone": int(device), "erase": erase, "by": mine["public"]}  # fmt: skip
        rest = {number: public[number] for number in names if number != device and number in public}
        return Goodbye(keys, self.state(conn)["heard"], mine["private"], secrets.token_hex(32), rest, letter)

    def moved(self, conn: sqlite3.Connection, keys: Keys, secret: bytes, last: dict[str, Any]) -> None:
        """The others go on where the new secret leads, and so does this one: what each knows it tells there anew."""
        told: Told = []
        ticked: list[int] = []
        with joined(conn):
            if self.keys(conn) != keys:  # read already
                return
            self.heard(conn, last, told, ticked)
            among.put(conn, among.SECRET, secret.decode())
            self.keep(conn, **ANEW)
            self.drop(conn, {str(last["gone"])})
        self.tell_pages(told)
        tell_done_elsewhere(conn, ticked, self.clock_ms() // 60_000, self.user_id)

    def left(self, conn: sqlite3.Connection, keys: Keys) -> None:
        """This device goes on by itself, with the week it has."""
        with joined(conn):
            if self.keys(conn) != keys:
                return
            Step(conn, self.user_id).unwatch()
            among.drop(conn, among.SECRET, among.PAIR, among.POST)
            self.drop(conn, set(self.names(conn)))
        self.tell_pages([])

    def drop(self, conn: sqlite3.Connection, gone: set[str]) -> None:
        """Devices that aren't among yours any more: their names, and their calendars, which nobody reads for you now.
        The events that were on them are in your week still."""
        for key in (DEVICES, PUBLIC, CALENDARS_OF):
            known = kv_get(conn, key, {}, self.user_id) or {}
            if known.keys() & gone:
                kv_set(conn, key, {k: v for k, v in known.items() if k not in gone}, self.user_id)
        taken_over(conn, {int(number) for number in gone} - {numbers.device(conn)}, self.user_id)

    def begin(self, conn: sqlite3.Connection) -> None:
        """You've read that it was removed: it's a Friday like any new one."""
        among.drop(conn, among.REMOVED)
        self.hub.publish("status.changed")

    def tell_pages(self, told: Told) -> None:
        for event, data in [("items.changed", None), ("status.changed", None), *told]:
            self.hub.publish(event, data)

    # ---- telling and hearing ----

    def noted(self, conn: sqlite3.Connection) -> None:
        """What you just changed, as of now: said later, it would look like you changed it then."""
        answers_told(conn)
        Step(conn, self.user_id).say(self.clock_ms())

    def to_send(self, conn: sqlite3.Connection) -> Letter | None:
        """What the others haven't heard; None when that's nothing. Written again until it has `arrived`."""
        with joined(conn):  # what's said while it's written down is in the next one
            changed = self.told(conn)
            letter = self.letter(conn, Step(conn, self.user_id), self.state(conn))
        if changed:
            for event in ("items.changed", "status.changed"):
                self.hub.publish(event, None)
            if self.supervisor is not None:
                self.supervisor.request(0, reason="devices")
        return letter

    def letter(self, conn: sqlite3.Connection, step: Step, state: dict[str, Any]) -> Letter | None:
        tell_cards(conn, self.clock_ms() // 60_000, self.user_id)
        step.say(self.clock_ms())
        said, upto = step.mine_since(state["sent"])
        if whole := state["letters"] >= MANY:
            said = step.everything()
        now, plan = generation(conn, self.user_id), current_plan(conn, self.user_id)
        made = plan is not None and plan["id"] != state["plan"] and plan["generation"] == now
        if not said and not made:
            return None
        plans = now != state["generation"]  # whether what's said changes the plan
        message: dict[str, Any] = {"v": VERSION, "device": step.device, "said": said, "plans": plans, "whole": whole}
        self.going = {"sent": upto, "generation": now, "letters": 1 if whole else state["letters"] + 1}
        if made and plan is not None:
            at = [max(self.clock_ms(), state["made"][0] + 1), step.device]  # after the last one, by any clock
            message["plan"] = {"for": step.digest(), "made": at} | plan_as_sent(conn, plan)
            self.going |= {"plan": plan["id"], "made": at}
        return Letter(packed(message), state["heard"] if whole else 0)

    def arrived(self, conn: sqlite3.Connection, n: int, born: str) -> None:
        """What was sent is where the others will find it: letter `n` of that box."""
        with joined(conn):
            if self.lost(conn, born):
                return
            next_one = n == self.state(conn)["heard"] + 1  # else others wrote meanwhile, and this one's read with them
            self.keep(conn, **self.going, born=born, **({"heard": n} if next_one else {}))
            self.going = {}

    def lost(self, conn: sqlite3.Connection, born: str | None) -> bool:
        """Whether the box isn't the one it was: nobody opened Friday for a year, or the postbox lost its letters. Each
        device then tells the new one all it knows."""
        was = self.state(conn)["born"]
        if was in (None, born):
            return False
        self.keep(conn, **ANEW)
        return True

    def came(self, conn: sqlite3.Connection, keys: Keys, born: str | None,
             letters: Sequence[tuple[int, bytes | None]]) -> Came:  # fmt: skip
        """The letters after the last one read, each opened (None: it couldn't be)."""
        if self.keys(conn) != keys:  # it reads another box since these were asked for
            return Came(again=True)
        if self.lost(conn, born):
            return Came(again=True)
        self.keep(conn, born=born)
        for n, sent in letters:
            if n <= self.state(conn)["heard"]:  # read meanwhile: two may ask at once
                continue
            told: Told = []
            ticked: list[int] = []
            try:
                if sent is None:
                    raise ValueError("it isn't sealed with your devices' key")
                if "gone" in (message := unpacked(sent)):
                    return Came(again=True, last=message)
                with joined(conn):
                    self.heard(conn, message, told, ticked)
                    self.read(conn, n)
            except Newer:
                raise
            except Exception as error:  # one bad letter mustn't keep the ones after it from being read
                note(conn, self.user_id, self.clock_ms() // 60_000, "Devices", "A letter from another device of yours "
                     "couldn't be read", f"{type(error).__name__}: {error}")  # fmt: skip
                self.read(conn, n)
            for event, data in told:
                self.hub.publish(event, data)
            tell_done_elsewhere(conn, ticked, self.clock_ms() // 60_000, self.user_id)
        return Came(again=False)

    def tz(self, conn: sqlite3.Connection) -> str:
        return str(load_settings(conn, self.user_id)["time"].timezone)

    def read(self, conn: sqlite3.Connection, n: int) -> None:
        self.keep(conn, heard=n, letters=self.state(conn)["letters"] + 1)

    def heard(self, conn: sqlite3.Connection, message: dict[str, Any], told: Told, ticked: list[int]) -> None:
        """What another device said, joined to this week; `told`: what to tell this one's pages once it's saved, and
        `ticked`, the to-dos you finished there."""
        step = Step(conn, self.user_id)
        if message["device"] == step.device:
            return
        if message["v"] > VERSION:
            raise Newer
        said = [Said(*one) for one in message["said"]]
        wanted, now = plan_wanted(conn, self.user_id), self.clock_ms() // 60_000
        tags = area_names(conn, self.user_id)
        if any(s.tbl == "cards" for s in said):  # what you answered here is said before it's weighed against theirs
            tell_cards(conn, now, self.user_id)
        places = any(s.tbl == "event_places" for s in said)
        known = events_elsewhere(conn, step.device, self.user_id) if places else {}
        with calendars_told(conn, said, now, self.user_id), done_elsewhere(conn, said, now, self.user_id) as finished:
            changed = step.hear(said, self.clock_ms())
            without_removed(conn, now, self.user_id)
        if places:
            self.one_of_each(conn, news(known, events_elsewhere(conn, step.device, self.user_id)))
            told_apart(conn, self.user_id)
        tags_heard(conn, tags, now, self.user_id)
        answers_heard(conn, step, said, now, self.user_id)
        loosened_too(conn, wanted, self.user_id)
        if message["whole"]:
            self.keep(conn, letters=0)
        if changed and message["plans"]:
            before = generation(conn, self.user_id) == self.state(conn)["generation"]
            bump_generation(conn, self.user_id)
            if before:  # nothing of your own to tell the others of: this was theirs
                self.keep(conn, generation=generation(conn, self.user_id))
            if self.supervisor is not None:
                self.supervisor.request(0 if step.last_by() == step.device else WAIT_S, reason="devices")
        if changed:
            told += [("items.changed", None), ("status.changed", None)]
        ticked += finished
        if message.get("plan"):
            self.plan_heard(conn, step, message["plan"], told)

    def one_of_each(self, conn: sqlite3.Connection, new: set[str]) -> bool:
        """Events of this device that turn out to be another's too, `new` to either: whether there were any."""
        made = made_there(conn, new, self.user_id)
        if made:
            as_one(conn, made, found_again(conn, made, self.tz(conn), self.user_id), self.user_id)
            told_too(conn, {*made.values()}, self.clock_ms() // 60_000, self.user_id)
        return bool(made)

    def told(self, conn: sqlite3.Connection) -> bool:
        """Where this device's events are, for the others, and whether that changed your week: one just read here can be
        one that's another's too (26 Dec: only what's just been heard was looked at, and an event the other had put
        there anew was here twice)."""
        before = events_told(conn, self.user_id)
        tell(conn, self.user_id)
        tell_brought(conn, self.user_id)
        if not self.one_of_each(conn, news(before, events_told(conn, self.user_id))):
            return False
        tell(conn, self.user_id)
        bump_generation(conn, self.user_id)
        return True

    def plan_heard(self, conn: sqlite3.Connection, step: Step, plan: dict[str, Any], told: Told) -> None:
        """Another's plan, taken when it's for this week, and made after the one here where that is too: of two made at
        once the later stands on every device. One here for the week as it was before says nothing of this one's."""
        now, here = generation(conn, self.user_id), current_plan(conn, self.user_id)
        for_this_week = here is not None and here["generation"] == now
        if plan["for"] != step.digest() or (for_this_week and plan["made"] <= self.state(conn)["made"]):
            return
        plan_id = take_plan(conn, plan, now, self.user_id)
        self.keep(conn, plan=plan_id, made=plan["made"])
        if self.supervisor is not None:
            self.supervisor.planned_elsewhere(plan_id, now)
        told.append(("plan.changed", {"plan_id": plan_id, "generation": now}))
