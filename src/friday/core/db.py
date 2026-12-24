"""SQLite: connection, migrations and small query helpers (DESIGN §7). No ORM."""

import logging
import sqlite3
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

MIGRATIONS = Path(__file__).parent / "migrations"


log = logging.getLogger("friday.db")
PATIENCE_MS = 30_000  # how long a write waits its turn: past five seconds a busy computer lost the change (24 Dec)
SLOW_MS = 300  # a wait for the write lock, or a hold of it, past this is logged: a click waits that long too
_waited: dict[int, float] = {}


def begin_write(conn: sqlite3.Connection, who: str) -> None:
    """BEGIN IMMEDIATE, timed: how long it waited for another writer is kept for `waited` (the command's log line),
    and said when it was long (12 Nov: clicks took seconds while something else held the lock, and the log couldn't
    say what)."""
    started = time.perf_counter()
    conn.execute("BEGIN IMMEDIATE")
    ms = (time.perf_counter() - started) * 1000
    _waited[id(conn)] = ms
    if ms > SLOW_MS:
        log.warning("%s waited %.0f ms for the database (another write held it)", who, ms)


def waited(conn: sqlite3.Connection) -> float:
    """How long this connection's last `begin_write` waited, in ms (0 when it didn't)."""
    return _waited.pop(id(conn), 0.0)


def held(who: str, since: float) -> None:
    """Say a write that held the lock long: `since` is time.perf_counter() when it took it."""
    ms = (time.perf_counter() - since) * 1000
    if ms > SLOW_MS:
        log.warning("%s held the database for %.0f ms (other writes waited)", who, ms)


def connect(path: str | Path) -> sqlite3.Connection:
    # Autocommit mode, so transactions are only the ones `transaction()` opens.
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute(f"PRAGMA busy_timeout = {PATIENCE_MS}")
    try:
        migrate(conn)
    except BaseException:
        conn.close()  # not left for the collector, holding the write lock while the error is kept
        raise
    return conn


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def number_of(path: Path) -> int:
    return int(path.name.split("_")[0])


def migrate(conn: sqlite3.Connection) -> None:
    """Every migration file not yet run, in order, each once. What ran is kept by name (`schema_migrations`), not only
    as the highest number (`user_version`, still kept): with two lines of versions (H236, 22 Nov), a fix's migration for
    everyone reaches test users whose line already ran higher numbers, and must still run for them."""
    files = sorted(MIGRATIONS.glob("*.sql"), key=lambda p: (number_of(p), p.name))
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY) STRICT")
    ran = {r[0] for r in conn.execute("SELECT name FROM schema_migrations")}
    if not ran and schema_version(conn):  # a database from before: every file up to its number ran
        ran = {p.name for p in files if number_of(p) <= schema_version(conn)}
        with transaction(conn):
            conn.executemany(
                "INSERT OR IGNORE INTO schema_migrations (name) VALUES (?)", [[name] for name in sorted(ran)]
            )
    for path in files:
        number = number_of(path)
        if path.name not in ran:
            assert all(c.isalnum() or c in "_." for c in path.name), path.name
            version = max(number, schema_version(conn))
            # Rebuilding a table (SQLite can't alter a CHECK) drops it while rows still point at it, so foreign
            # keys are off for the migration and checked once it is done (SQLite's documented procedure).
            conn.execute("PRAGMA foreign_keys = OFF")
            try:
                # The database to itself first, then its name: when another Friday ran it while this one waited (the
                # app and an assistant starting together after an update), the name stops the script before the rest
                # (23 Dec, the audit). Within the script, as executescript ends any transaction begun before it.
                conn.executescript(
                    f"BEGIN IMMEDIATE;\nINSERT INTO schema_migrations (name) VALUES ('{path.name}');\n"
                    f"{path.read_text()}\nPRAGMA user_version = {version};\nCOMMIT;"
                )
            except BaseException as error:
                # A statement that fails stops the script inside its transaction: none of it is kept (audit, 12 Nov)
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                if isinstance(error, sqlite3.IntegrityError) and one(
                    conn, "SELECT 1 FROM schema_migrations WHERE name = ?", [path.name]
                ):
                    continue
                raise
            finally:
                conn.execute("PRAGMA foreign_keys = ON")
            broken = conn.execute("PRAGMA foreign_key_check").fetchall()
            if broken:
                raise sqlite3.IntegrityError(f"migration {path.name} left broken references: {broken[:3]}")


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


@contextmanager
def joined(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Part of the transaction going on, or one of its own when there's none: for what's read, changed and written back
    whole. Two threads doing that at once lost one's change (23 Dec, the audit: the planner's banner and the job
    loop's, 167 times in 200)."""
    if conn.in_transaction:
        yield conn
        return
    with transaction(conn):
        yield conn


def rows(conn: sqlite3.Connection, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
    return [dict(row) for row in conn.execute(sql, params)]


def one(conn: sqlite3.Connection, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
    row = conn.execute(sql, params).fetchone()
    return dict(row) if row else None
