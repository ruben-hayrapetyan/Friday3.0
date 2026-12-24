"""How the AI's command (claude, codex, agy, gemini) has fared with what waits to be read (23 Dec, the audit: its limit
reached or signed out, every message and syllabus was marked failed for good, one after another, though the line said
Friday tries again by itself). While it doesn't answer, everything waits, and it's asked again after ten minutes, then
twenty, forty, and every hour: a command that hangs takes three minutes to give up, on the thread every job shares.

What it failed on goes behind everything else. One it fails on three times, having read something else each time
before, is that input's own trouble: it's given up, so it holds nothing up."""

import sqlite3
from typing import Any

from friday.core.db import one
from friday.planner.store import kv_get, kv_set

KEY = "ai_command"
FIRST_MIN, MOST_MIN, TRIES = 10, 60, 3


class AiCommand:
    def __init__(self, conn: sqlite3.Connection, user_id: int) -> None:
        self.conn, self.user_id = conn, user_id
        kept: dict[str, Any] = kv_get(conn, KEY, {}, user_id)
        self.next: int = kept.get("next", 0)  # when it's asked again, in UTC minutes
        self.in_a_row: int = kept.get("in_a_row", 0)  # failures since it last answered
        self.well: bool = kept.get("well", False)  # it has read something since its last failure
        self.failed: dict[str, int] = kept.get("failed", {})  # an input → its failures while the command was well
        self.why: str | None = kept.get("why")  # why it isn't asked, said on what waits for it
        self.asked: int = kept.get("asked", 0)  # how many times you've asked (`ask_now`)

    def keep(self) -> None:
        kept = {"next": self.next, "in_a_row": self.in_a_row, "well": self.well, "failed": self.failed,
                "why": self.why, "asked": self.asked}  # fmt: skip
        kv_set(self.conn, KEY, kept, self.user_id)

    def ask_now(self, another: bool = False) -> None:
        """You asked for something to be read, or chose `another` AI: it's asked at the next pass."""
        self.asked += 1
        self.next, self.why = 0, None
        if another:
            self.in_a_row = 0
        self.keep()

    def failed_before(self, raw_id: int) -> bool:
        return str(raw_id) in self.failed

    def in_line(self, pending: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Oldest first, then what it has failed on, the fewest times first."""
        return sorted(pending, key=lambda r: (self.failed.get(str(r["id"]), -1), r["id"]))

    def answered(self) -> None:
        if self.in_a_row or (self.failed and not self.well):
            self.next, self.in_a_row, self.well, self.why = 0, 0, True, None
            self.keep()

    def failed_on(self, raw_id: int, now_utc: int, why: str) -> bool:
        """It gave no answer to this input; True when that's the input's own trouble. A command that hangs takes three
        minutes to say so: what you asked for meanwhile still has it asked at the next pass (24 Dec, the audit: another
        AI chosen then waited out this one's hour)."""
        times = self.failed.pop(str(raw_id), 0) + int(self.well)
        given_up = times >= TRIES
        self.failed = {k: n for k, n in self.failed.items() if self.waits(int(k))}
        if not given_up:
            self.failed[str(raw_id)] = times
        self.well = False
        self.next = now_utc + min(FIRST_MIN * 2**self.in_a_row, MOST_MIN)
        self.in_a_row = min(self.in_a_row + 1, 10)
        self.why = why
        now: dict[str, Any] = kv_get(self.conn, KEY, {}, self.user_id)
        if now.get("asked", 0) != self.asked:
            self.asked, self.next, self.why = now["asked"], now_utc + 1, None  # not again in the pass it hung in
            self.in_a_row = min(self.in_a_row, now.get("in_a_row", 0))
        self.keep()
        return given_up

    def waits(self, raw_id: int) -> bool:
        return one(self.conn, "SELECT 1 FROM raw_inputs WHERE id = ? AND status = 'new'", [raw_id]) is not None
