"""What this Friday tells your other devices, what it hears from them, and which of them plans (25 Dec, change 1). The
messages are made and read here; how they're sealed and carried is each device's own (web/src/page/post.ts).

Any device can plan, so one does for all: the one you changed something on last. The others take its plan, so all show
the same week; one that hears no plan in `WAIT_S` makes its own, and passes that on. A plan says which week it was made
for (`Step.digest`): one for a week this device doesn't have, or no longer has, isn't taken."""

import json
import sqlite3
import time
import zlib
from collections.abc import Callable
from typing import Any

from friday.commands.registry import bump_generation
from friday.core.db import joined, rows
from friday.devices.changes import TABLES, Said, Step
from friday.planner.service import plan_as_sent, take_plan
from friday.planner.store import current_plan, generation, kv_get, kv_set
from friday.server.events import Hub
from friday.server.worker import Supervisor

KEY = "in_step_with"  # kv: how far this device has told and heard
DEVICES = "devices"  # kv: {number: name}, the same on all of them
VERSION = 1
MINE = "\x01"  # after the name of a tag that was here before this device joined
WAIT_S = 45.0  # a full plan takes up to half a minute on a phone
NOTHING: dict[str, Any] = {"sent": 0, "generation": 0, "plan": None, "made": [0, 0]}


def packed(message: dict[str, Any]) -> bytes:
    return zlib.compress(json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode())


def unpacked(sent: bytes) -> dict[str, Any]:
    return json.loads(zlib.decompress(sent))


def now_ms() -> int:
    return int(time.time() * 1000)


class Link:
    def __init__(self, hub: Hub, supervisor: Supervisor | None, clock_ms: Callable[[], int] = now_ms,
                 user_id: int = 1) -> None:  # fmt: skip
        self.hub, self.supervisor, self.clock_ms, self.user_id = hub, supervisor, clock_ms, user_id
        self.going: dict[str, Any] = {}  # what's true once what's being sent has arrived

    def state(self, conn: sqlite3.Connection) -> dict[str, Any]:
        return NOTHING | (kv_get(conn, KEY, {}, self.user_id) or {})

    def keep(self, conn: sqlite3.Connection, **now: Any) -> None:
        kv_set(conn, KEY, self.state(conn) | now, self.user_id)

    # ---- beginning and joining ----

    def begin(self, conn: sqlite3.Connection, name: str) -> None:
        """The first of your devices: from now on what it changes is noted, and all it has is there to tell."""
        with joined(conn):
            step = Step(conn, self.user_id)
            step.watch()
            self.call(conn, step.device, name)
            step.say(self.clock_ms())

    def join(self, conn: sqlite3.Connection, sent: list[bytes], name: str, bring: bool) -> None:
        """This device among those that sent all this: their week and their settings, with what's on this one already
        when you `bring` it."""
        with joined(conn):
            step, messages = Step(conn, self.user_id), [unpacked(one) for one in sent]
            conn.execute("PRAGMA defer_foreign_keys = ON")
            for table in TABLES:
                if not bring or TABLES[table].by_entry:
                    step.clear(table)
            conn.execute(f"UPDATE areas SET name = name || '{MINE}'")  # two tags can't have one name, if only until
            # `made_one` has made them one
            for message in messages:
                step.hear([Said(*one) for one in message["said"]], self.clock_ms())
            self.made_one(conn, step)
            bump_generation(conn, self.user_id)
            self.keep(conn, **NOTHING | {"generation": generation(conn, self.user_id)})
            for message in messages:  # before this device has said anything itself: their plan is for their week
                if message.get("plan"):
                    self.plan_heard(conn, step, message["plan"])
            step.watch()
            self.call(conn, step.device, name)
            step.say(self.clock_ms())
        if self.supervisor is not None and self.state(conn)["plan"] is None:
            self.supervisor.request(0, reason="devices")
        for event in ("items.changed", "status.changed"):
            self.hub.publish(event)

    def made_one(self, conn: sqlite3.Connection, step: Step) -> None:
        """What's on this device already that the others have too: a tag of one name, and a repeat of one name and
        rule (Lunch every day, which each Friday sets up), are theirs."""
        theirs = {(tbl, json.loads(key)[0]) for tbl, key in conn.execute("SELECT DISTINCT tbl, key FROM in_step WHERE "
                  "tbl IN ('areas', 'series')")}  # fmt: skip
        of = lambda tbl: rows(conn, f"SELECT * FROM {tbl} WHERE user_id = ?", [self.user_id])  # noqa: E731
        tags = {r["name"].strip().lower(): r["id"] for r in of("areas") if ("areas", r["id"]) in theirs}
        for r in of("areas"):
            if ("areas", r["id"]) in theirs:
                continue
            name = r["name"].removesuffix(MINE)
            if (there := tags.get(name.strip().lower())) is None:
                conn.execute("UPDATE areas SET name = ? WHERE id = ?", [name, r["id"]])
            else:
                conn.execute("UPDATE items SET area_id = ? WHERE area_id = ?", [there, r["id"]])
                conn.execute("UPDATE series SET template = json_set(template, '$.area_id', ?) "
                             "WHERE json_extract(template, '$.area_id') = ?", [there, r["id"]])  # fmt: skip
                conn.execute("DELETE FROM areas WHERE id = ?", [r["id"]])
        called = lambda r: (str(json.loads(r["template"]).get("title")).strip().lower(), r["rrule"])  # noqa: E731
        repeats = {called(r) for r in of("series") if ("series", r["id"]) in theirs}
        for r in of("series"):
            if ("series", r["id"]) not in theirs and called(r) in repeats:
                conn.execute("DELETE FROM items WHERE series_id = ?", [r["id"]])
                conn.execute("DELETE FROM series WHERE id = ?", [r["id"]])

    def call(self, conn: sqlite3.Connection, number: int, name: str) -> None:
        kv_set(conn, DEVICES, self.names(conn) | {str(number): name}, self.user_id)

    def names(self, conn: sqlite3.Connection) -> dict[str, str]:
        """Your devices by number, as each is called on all of them."""
        return kv_get(conn, DEVICES, {}, self.user_id) or {}

    # ---- telling and hearing ----

    def noted(self, conn: sqlite3.Connection) -> None:
        """What you just changed, as of now: said later, it would look like you changed it then."""
        Step(conn, self.user_id).say(self.clock_ms())

    def to_send(self, conn: sqlite3.Connection) -> bytes | None:
        """What the others haven't heard; None when that's nothing. Sent again until `arrived`."""
        step, state = Step(conn, self.user_id), self.state(conn)
        step.say(self.clock_ms())
        said, upto = step.mine_since(state["sent"])
        now, plan = generation(conn, self.user_id), current_plan(conn, self.user_id)
        made = plan is not None and plan["id"] != state["plan"] and plan["generation"] == now
        if not said and not made:
            return None
        plans = now != state["generation"]  # whether what's said changes the plan
        message: dict[str, Any] = {"v": VERSION, "device": step.device, "said": said, "plans": plans}
        self.going = {"sent": upto, "generation": now}
        if made and plan is not None:
            at = [max(self.clock_ms(), state["made"][0] + 1), step.device]  # after the last one, by any clock
            message["plan"] = {"for": step.digest(), "made": at} | plan_as_sent(conn, plan)
            self.going |= {"plan": plan["id"], "made": at}
        return packed(message)

    def arrived(self, conn: sqlite3.Connection) -> None:
        """What was sent is where the others will find it."""
        self.keep(conn, **self.going)
        self.going = {}

    def heard(self, conn: sqlite3.Connection, sent: bytes) -> bool:
        """What another device sent, joined to this week. Whether anything here is other than it was."""
        message, step = unpacked(sent), Step(conn, self.user_id)
        if message["device"] == step.device:
            return False
        changed = step.hear([Said(*one) for one in message["said"]], self.clock_ms())
        if changed and message["plans"]:
            before = generation(conn, self.user_id) == self.state(conn)["generation"]
            bump_generation(conn, self.user_id)
            if before:  # nothing of your own to tell the others of: this was theirs
                self.keep(conn, generation=generation(conn, self.user_id))
            if self.supervisor is not None:
                self.supervisor.request(0 if step.last_by() == step.device else WAIT_S, reason="devices")
        taken = self.plan_heard(conn, step, message["plan"]) if message.get("plan") else False
        if changed:
            self.hub.publish("items.changed")
            self.hub.publish("status.changed")
        return bool(changed) or taken

    def plan_heard(self, conn: sqlite3.Connection, step: Step, plan: dict[str, Any]) -> bool:
        if plan["for"] != step.digest() or plan["made"] <= self.state(conn)["made"]:
            return False
        now = generation(conn, self.user_id)
        plan_id = take_plan(conn, plan, now, self.user_id)
        self.keep(conn, plan=plan_id, made=plan["made"])
        if self.supervisor is not None:
            self.supervisor.planned_elsewhere(plan_id, now)
        self.hub.publish("plan.changed", {"plan_id": plan_id, "generation": now})
        return True
