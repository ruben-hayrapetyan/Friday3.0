"""What this Friday knows of itself among your devices (25 Dec, change 1): its number, the secret they share, and how
far it has told the others and heard them. In a table of its own: going back to a backup leaves it as it is, and a
backup doesn't have the secret in it."""

import json
import sqlite3
from typing import Any

from friday.core.db import one

NUMBER, SECRET, POST = "number", "secret", "post"
GROUP = "group"  # any text, the same on devices that number their rows together, those that left too
PAIR = "pair"  # {private, public}: what another device seals for this one alone
REMOVED = "removed"  # you removed this device, and it was erased: what the one you did it on is called
OWN = "own"  # any text, another in each Friday: what it names in Google before it has others is its own
DEVICES = "devices"  # kv: {number: name}, what each is called on all of them
PUBLIC = "device_keys"  # kv: {number: the public half of its pair}


def get(conn: sqlite3.Connection, name: str, otherwise: Any = None) -> Any:
    found = one(conn, "SELECT value FROM among WHERE name = ?", [name])
    return json.loads(found["value"]) if found else otherwise


def put(conn: sqlite3.Connection, name: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO among (name, value) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value",
        [name, json.dumps(value)],
    )


def drop(conn: sqlite3.Connection, *names: str) -> None:
    conn.executemany("DELETE FROM among WHERE name = ?", [[name] for name in names])
