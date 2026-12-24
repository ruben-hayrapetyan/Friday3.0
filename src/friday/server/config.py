"""`friday.toml` (DESIGN §22.9): at start and within a minute of a change, the whole file is validated, then each
key it sets is written through `settings_set` as actor `config`, logged and undoable. A table changes only what it
names; the rest of that setting stays as it is. The keys it sets are remembered in `kv` (`config_keys`); the app shows
them read-only and `settings_set` refuses them from anyone else.
"""

import sqlite3
import tomllib
from pathlib import Path
from typing import Any

from friday.commands.registry import run
from friday.commands.settings import check_default_pace, check_patterns
from friday.core.settings import changed_in_part, to_json, validate_value
from friday.planner.store import kv_get, kv_set, load_settings
from friday.server.worker import set_problem

KEPT = "Friday keeps the settings it had."


def apply_config(conn: sqlite3.Connection, now_utc: int, path: Path, user_id: int = 1) -> list[str]:
    """Apply the file if it changed since last time; returns the keys written. It's all checked before anything is
    written, and taken as read only once all of it is saved: with the database busy, or the file not to be opened just
    now, the next minute tries again (24 Dec, the second audit: noted as read first, one key that couldn't be saved
    left those after it undone for good, all of them locked in the app and nothing said)."""
    stamp = path.stat().st_mtime_ns if path.exists() else None
    if stamp == kv_get(conn, "config_stamp", None, user_id):
        return []
    document: dict[str, Any] = {}
    written: list[str] = []
    trouble = None
    try:
        if stamp is not None:
            document = tomllib.loads(path.read_text())
        current = load_settings(conn, user_id)
        values = checked(document, current)
        for key, value in values.items():
            if to_json(key, value) != to_json(key, current[key]):
                run(conn, "settings_set", {"key": key, "value": to_json(key, value)}, now_utc=now_utc, actor="config",
                    user_id=user_id, provisional=False)  # fmt: skip
                written.append(key)
    except OSError as error:
        set_problem(conn, user_id, "config", f"Your settings file can't be opened ({path}): {error.strerror}. {KEPT}")
        return written
    except ValueError as error:  # not TOML, not a value a key takes, or refused as it's saved (FieldError)
        said = str(error).removeprefix("value: ")
        trouble = f"Your settings file isn't used until it's fixed ({path}): {said}. {KEPT}"
    set_problem(conn, user_id, "config", trouble)
    if trouble is None:
        kv_set(conn, "config_keys", sorted(values), user_id)
        kv_set(conn, "config_zone", "timezone" in document.get("time", {}), user_id)  # settings_set in_the_file
    kv_set(conn, "config_stamp", stamp, user_id)
    return written


def checked(document: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """Each key the file sets, its table laid over the setting as it is, and valid beside the others."""
    values = {}
    for key, table in document.items():
        values[key] = validate_value(key, changed_in_part(key, current[key], table) if key in current else table)
    if "categories" in values:
        check_patterns(values["categories"])
    if "pace" in values or "paces" in values:  # together, whichever of them the file sets
        then = {**current, **values}
        check_default_pace(then["pace"].default, then["paces"])
    return values
