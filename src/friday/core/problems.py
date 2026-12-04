"""What went wrong, kept for Settings → Advanced → Diagnose (3 Dec, a tester's screenshot: "Friday couldn't read Apple
Reminders (FieldError): ... the details are in Settings → Advanced → Diagnose", where nothing was; the words date from
8 Nov, the page was never built, and the details went only to the server's log). Each: when, where (Apple Reminders,
a job), what in words, and the detail a bug report needs. The last 100, newest last, in the kv table."""

import json
import sqlite3
import traceback

from friday.core.time import format_utc

KEY = "problems"
KEPT = 100


def note(conn: sqlite3.Connection, user_id: int, now_utc: int, where: str, what: str, detail: str = "") -> None:
    found = conn.execute("SELECT value FROM kv WHERE user_id = ? AND key = ?", [user_id, KEY]).fetchone()
    kept = json.loads(found[0]) if found else []
    kept = [*kept, {"at": format_utc(now_utc), "where": where, "what": what, "detail": detail[-4000:]}][-KEPT:]
    conn.execute(
        "INSERT INTO kv (user_id, key, value) VALUES (?, ?, ?) ON CONFLICT (user_id, key) DO UPDATE SET value = "
        "excluded.value",
        [user_id, KEY, json.dumps(kept)],
    )


def kept(conn: sqlite3.Connection, user_id: int) -> list[dict[str, str]]:
    found = conn.execute("SELECT value FROM kv WHERE user_id = ? AND key = ?", [user_id, KEY]).fetchone()
    return json.loads(found[0]) if found else []


def detail_of(error: BaseException) -> str:
    """The error and where in Friday it came from: its type and words, then the last frames."""
    frames = traceback.format_exception(type(error), error, error.__traceback__)
    return "".join(frames[-8:]).strip()
