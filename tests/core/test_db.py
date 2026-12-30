import json
import re
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from friday.core import db
from friday.core.db import connect, one, rows, schema_version, transaction

TABLES = {
    "users", "areas", "series", "items", "dependencies", "pins", "plans", "blocks", "progress", "timer",
    "source_writes", "reviews", "completions", "day_overrides", "pace_periods", "settings", "command_log",
    "notifications", "comparisons", "learned_profile", "checkins", "push_subscriptions", "job_runs", "kv", "sources",
    "raw_inputs", "suggestions", "event_writes", "sleep_marks", "meals", "naps", "vacations", "vacation_ticks", "zones",
    "schema_migrations", "among", "numbered", "in_step", "touched", "event_places", "cards",
    "sqlite_sequence",  # SQLite's own, for the one table whose numbers are never given twice (event_writes)
}  # fmt: skip
NOW = "2026-10-18T10:00Z"


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    return connect(tmp_path / "friday.db")


def add_item(conn: sqlite3.Connection, **changes: object) -> int:
    fields = {"title": "PS5", "when_kind": "window", "amount": "fixed", "shape": "split",
              "created_utc": NOW, "updated_utc": NOW} | changes  # fmt: skip
    sql = f"INSERT INTO items ({', '.join(fields)}) VALUES ({', '.join('?' * len(fields))})"
    return conn.execute(sql, list(fields.values())).lastrowid  # type: ignore[return-value]


def test_schema_creates_every_table(conn: sqlite3.Connection) -> None:
    names = {r["name"] for r in rows(conn, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert names == TABLES
    assert schema_version(conn) == 62


def test_a_change_waits_its_turn_on_a_busy_computer(tmp_path: Path) -> None:
    """24 Dec, the whole suite on a busy machine: forty changes sent at once, and an edit that had waited five seconds
    for the ones before it was answered "Something went wrong inside Friday (OperationalError)", and lost."""
    first, second = connect(tmp_path / "friday.db"), connect(tmp_path / "friday.db")
    first.execute("BEGIN IMMEDIATE")
    let_go = threading.Timer(6, lambda: first.execute("COMMIT"))
    let_go.start()
    began = time.monotonic()
    try:
        db.begin_write(second, "edit")
    finally:
        let_go.join()
    assert time.monotonic() - began > 5
    second.execute("COMMIT")


def test_every_table_is_strict_and_has_a_user(conn: sqlite3.Connection) -> None:
    # which migrations ran, the last numbers given, and what your devices told each other: the database's, not a user's
    theirs = {"schema_migrations", "sqlite_sequence", "among", "numbered", "in_step", "touched"}
    for table in TABLES - {"users"} - theirs:
        columns = {r["name"] for r in rows(conn, f"PRAGMA table_info({table})")}
        assert "user_id" in columns, table
        assert "STRICT" in one(conn, "SELECT sql FROM sqlite_master WHERE name = ?", [table])["sql"], table


def test_reconnecting_does_not_migrate_twice(tmp_path: Path) -> None:
    connect(tmp_path / "friday.db").close()
    assert schema_version(connect(tmp_path / "friday.db")) == 62


def test_wal_and_foreign_keys_are_on(conn: sqlite3.Connection) -> None:
    assert one(conn, "PRAGMA journal_mode")["journal_mode"] == "wal"
    with pytest.raises(sqlite3.IntegrityError):
        add_item(conn, area_id=99)


@pytest.mark.parametrize(
    "changes", [{"when_kind": "sometime"}, {"amount": "lots"}, {"status": "maybe"}, {"importance": 9}]
)
def test_enums_are_checked(conn: sqlite3.Connection, changes: dict) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        add_item(conn, **changes)


def test_only_one_current_plan(conn: sqlite3.Connection) -> None:
    sql = ("INSERT INTO plans (created_utc, generation, reason, status, stage_values, solve_seconds, report) "
           "VALUES (?, 1, 'test', 'current', '{}', 0, '{}')")  # fmt: skip
    conn.execute(sql, [NOW])
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, [NOW])


def test_occurrences_are_unique_per_series_date_and_count(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT INTO series (template, rrule, dtstart_local, created_utc, updated_utc) "
                 "VALUES ('{}', 'FREQ=DAILY', '2026-10-18T04:00', ?, ?)", [NOW, NOW])  # fmt: skip
    add_item(conn, series_id=1, occurrence_date="2026-10-18", occurrence_n=1)
    with pytest.raises(sqlite3.IntegrityError):
        add_item(conn, series_id=1, occurrence_date="2026-10-18", occurrence_n=1)


def test_actors_are_checked(conn: sqlite3.Connection) -> None:
    sql = "INSERT INTO command_log (at_utc, actor, command, input, result) VALUES (?, ?, 'add', '{}', '{}')"
    conn.execute(sql, [NOW, "agent:assistant"])
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, [NOW, "someone"])


def test_a_failed_transaction_leaves_nothing(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError), transaction(conn):
        add_item(conn)
        add_item(conn, amount="lots")
    assert rows(conn, "SELECT id FROM items") == []


def test_a_migration_that_fails_takes_back_all_of_itself_and_holds_no_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # It left its transaction open on a connection the error still pointed to: every other write waited on the lock
    # until that connection was collected (audit, 12 Nov).
    folder = tmp_path / "migrations"
    folder.mkdir()
    latest = max(int(path.name.split("_")[0]) for path in db.MIGRATIONS.glob("*.sql"))
    for path in db.MIGRATIONS.glob("*.sql"):
        (folder / path.name).write_text(path.read_text())
    (folder / "999_broken.sql").write_text("CREATE TABLE half (x INTEGER) STRICT;\nINSERT INTO nowhere VALUES (1);\n")
    monkeypatch.setattr(db, "MIGRATIONS", folder)
    with pytest.raises(sqlite3.OperationalError) as failed:
        connect(tmp_path / "friday.db")
    other = sqlite3.connect(tmp_path / "friday.db", timeout=0, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")  # no other writer holds it
    other.execute("ROLLBACK")
    assert failed.value is not None and schema_version(other) == latest
    assert other.execute("SELECT 1 FROM sqlite_master WHERE name = 'half'").fetchone() is None


def test_migration_2_keeps_sent_notifications_and_adds_the_check_kind(tmp_path: Path) -> None:
    conn = connect(tmp_path / "friday.db")
    conn.execute(
        "INSERT INTO notifications (kind, dedup_key, channel, sent_utc, title) "
        "VALUES ('check', 'k', 'app', 'x', 'Did you?')"
    )
    assert one(conn, "SELECT title FROM notifications")["title"] == "Did you?"


def test_rebuilding_the_log_keeps_undone_links_on_an_existing_database(tmp_path: Path) -> None:
    import sqlite3 as lite

    from friday.core.db import MIGRATIONS

    path = tmp_path / "old.db"
    old = lite.connect(path, isolation_level=None)
    for name in ("001_initial.sql", "002_notifications.sql"):
        old.executescript((MIGRATIONS / name).read_text())
    old.execute("PRAGMA user_version = 2")
    old.execute(
        "INSERT INTO command_log (id, at_utc, actor, command, input, result) VALUES (1, 'x', 'you', 'add', '{}', '{}')"
    )
    old.execute(
        "INSERT INTO command_log (id, at_utc, actor, command, input, result) VALUES (2, 'x', 'you', 'undo', '{}', '{}')"
    )
    old.execute("UPDATE command_log SET undone_by = 2 WHERE id = 1")
    old.close()
    conn = connect(path)
    assert schema_version(conn) == 62
    assert one(conn, "SELECT undone_by FROM command_log WHERE id = 1")["undone_by"] == 2
    conn.execute(
        "INSERT INTO command_log (at_utc, actor, command, input, result) VALUES ('x', 'sync:Canvas', 'add', '{}', '{}')"
    )


def test_migration_4_clears_what_the_old_reading_left_for_the_next_sync(tmp_path: Path) -> None:
    from friday.core.db import MIGRATIONS

    path = tmp_path / "old.db"
    old = sqlite3.connect(path, isolation_level=None)
    for name in ("001_initial.sql", "002_notifications.sql", "003_inbox.sql"):
        old.executescript((MIGRATIONS / name).read_text())
    old.execute("PRAGMA user_version = 3")
    old.executescript(
        """
        INSERT INTO sources (id, kind, name, config) VALUES (1, 'gcal', 'primary', '{"calendar": "me@x"}'),
            (2, 'gcal', '1. Projects', '{"calendar": "me@x"}'), (3, 'gmail', 'Gmail', '{}');
        INSERT INTO raw_inputs (id, source_id, external_id, received_utc, content_hash, content, status, error)
        VALUES (1, 1, 'chem_1', 'x', 'h', 'c', 'extracted', NULL), (2, 3, 'm1', 'x', 'h', 'c', 'failed',
            'Error code: 401 - invalid x-api-key'), (3, 3, 'm2', 'x', 'h', 'c', 'failed', 'bad pdf');
        INSERT INTO suggestions (raw_input_id, command, input, quotes, created_utc)
        VALUES (1, 'add', '{"title": "CHEM"}', '{}', 'x');
        """
    )
    old.close()
    conn = connect(path)
    assert rows(conn, "SELECT * FROM suggestions") == []
    assert [r["external_id"] for r in rows(conn, "SELECT * FROM raw_inputs ORDER BY id")] == ["m1", "m2"]
    assert [r["status"] for r in rows(conn, "SELECT * FROM raw_inputs ORDER BY id")] == ["new", "failed"]
    assert [r["name"] for r in rows(conn, "SELECT * FROM sources WHERE kind = 'gcal'")] == ["primary"]


def test_migration_5_renames_commitment_to_event_and_adds_the_new_kinds(tmp_path: Path) -> None:
    from friday.core.db import MIGRATIONS

    path = tmp_path / "old.db"
    old = sqlite3.connect(path, isolation_level=None)
    for name in ("001_initial.sql", "002_notifications.sql", "003_inbox.sql", "004_reread_inputs.sql"):
        old.executescript((MIGRATIONS / name).read_text())
    old.execute("PRAGMA user_version = 4")
    old.executescript(
        """
        INSERT INTO settings (key, value, version, updated_utc) VALUES
            ('presets', '{"Commitment": {"when": "fixed", "event_kind": "other"}}', 1, 'x'),
            ('kind_order', '["Commitment", "Class"]', 1, 'x');
        """
    )
    add_item(old, preset="Commitment")  # type: ignore[arg-type]
    old.close()
    conn = connect(path)
    assert one(conn, "SELECT preset FROM items")["preset"] == "Event"
    presets = json.loads(one(conn, "SELECT value FROM settings WHERE key = 'presets'")["value"])
    assert set(presets) == {"Event", "Exam", "Meeting", "Appointment", "Task", "Work task"}  # 031 adds the last two
    assert json.loads(one(conn, "SELECT value FROM settings WHERE key = 'kind_order'")["value"]) == ["Event", "Class"]


def test_migration_6_rereads_waiting_events_fixes_unacceptable_suggestions_and_clears_the_plan_ahead(
    tmp_path: Path,
) -> None:
    from friday.core.db import MIGRATIONS

    path = tmp_path / "old.db"
    old = sqlite3.connect(path, isolation_level=None)
    for name in sorted(p.name for p in MIGRATIONS.glob("00[1-5]_*.sql")):
        old.executescript((MIGRATIONS / name).read_text())
    old.execute("PRAGMA user_version = 5")
    item = add_item(old)
    old.executescript(
        f"""
        INSERT INTO sources (id, kind, name, config)
        VALUES (1, 'gcal', 'Personal', '{{}}'), (2, 'gmail', 'Gmail', '{{}}');
        INSERT INTO raw_inputs (id, source_id, external_id, received_utc, content_hash, content)
        VALUES (1, 1, 'bday', 'x', 'h', 'c'), (2, 2, 'm1', 'x', 'h', 'c');
        INSERT INTO suggestions (id, raw_input_id, batch, command, input, quotes, created_utc) VALUES
            (1, 1, 'repeat:bday', 'add', '{{"title": "Birthday", "start": "2099-11-03T00:00"}}', '{{}}', 'x'),
            (2, 2, NULL, 'add', '{{"title": "Meet advisor", "preset": "Meeting"}}', '{{}}', 'x'),
            (3, 2, NULL, 'add', '{{"title": "Fix FAFSA", "preset": "Assignment"}}', '{{}}', 'x'),
            (4, 2, NULL, 'add', '{{"title": "A4", "preset": "Assignment", "due": "2020-10-18T23:59"}}', '{{}}', 'x');
        INSERT INTO plans (id, created_utc, generation, reason, status, stage_values, solve_seconds, report)
        VALUES (1, 'x', 1, 'x', 'current', '{{}}', 0, '{{}}');
        INSERT INTO blocks (plan_id, item_id, start_utc, end_utc, cost) VALUES
            (1, {item}, '2020-01-01T10:00Z', '2020-01-01T10:30Z', '{{}}'),
            (1, {item}, '2099-01-01T10:00Z', '2099-01-01T10:30Z', '{{}}');
        """
    )
    old.close()
    conn = connect(path)
    assert schema_version(conn) == 62
    assert one(conn, "SELECT content_hash FROM raw_inputs WHERE id = 1")["content_hash"] == ""
    found = {r["id"]: (r["status"], json.loads(r["input"])) for r in rows(conn, "SELECT * FROM suggestions")}
    assert found[2] == ("pending", {"title": "Meet advisor", "preset": "Errand"})
    assert found[3] == ("pending", {"title": "Fix FAFSA", "preset": "Assignment", "firmness": "none"})
    assert found[4][0] == "superseded"
    assert [b["start_utc"] for b in rows(conn, "SELECT * FROM blocks")] == ["2020-01-01T10:00Z"]
    assert "thread_id" in {c[1] for c in conn.execute("PRAGMA table_info(raw_inputs)")}


def test_migration_7_brings_kept_default_rules_and_keywords_up_to_date_and_clears_the_plan_ahead(
    tmp_path: Path,
) -> None:
    from friday.core.db import MIGRATIONS

    path = tmp_path / "old.db"
    old = sqlite3.connect(path, isolation_level=None)
    for name in sorted(p.name for p in MIGRATIONS.glob("00[1-6]_*.sql")):
        old.executescript((MIGRATIONS / name).read_text())
    old.execute("PRAGMA user_version = 6")
    item = add_item(old)
    kept = [{"type": "deep_run", "name": "deep_run", "weight": 4, "params": {"threshold": "3h"}},
            {"type": "even_load", "name": "even_load", "weight": 1, "stage": None, "params": {}}]  # fmt: skip
    keywords = ["due", "deadline", "exam", "quiz", "assignment", "submit", "meeting", "invite", "reschedule",
                "cancelled"]  # fmt: skip
    old.execute(
        "INSERT INTO settings (key, value, version, updated_utc) VALUES ('rules', ?, 1, 'x'), ('gmail', ?, 1, 'x')",
        [json.dumps(kept), json.dumps({"enabled": True, "keywords": keywords})],
    )
    old.executescript(
        f"""
        INSERT INTO sources (id, kind, name, config, last_sync_utc) VALUES (1, 'gcal', 'Canvas', '{{}}', 'x');
        INSERT INTO plans (id, created_utc, generation, reason, status, stage_values, solve_seconds, report)
        VALUES (1, 'x', 1, 'x', 'current', '{{}}', 0, '{{}}');
        INSERT INTO blocks (plan_id, item_id, start_utc, end_utc, cost)
        VALUES (1, {item}, '2099-01-01T10:00Z', '2099-01-01T10:30Z', '{{}}');
        """
    )
    old.close()
    conn = connect(path)
    rules = {r["name"]: r for r in json.loads(one(conn, "SELECT value FROM settings WHERE key = 'rules'")["value"])}
    # elastic_minimum from migration 8, same_course from 27, exam prep spread from 36 (no buffer here: at the end)
    assert list(rules) == [
        "deep_run",
        "even_load",
        "finish_early",
        "elastic_minimum",
        "same_course",
        "exam_prep_spread",
    ]
    assert rules["deep_run"]["scope"] == {"energy": ["deep", "light"]} and rules["even_load"]["stage"] == "preferences"
    assert rules["finish_early"]["scope"] == {"except_preset": ["Exam prep"]}
    gmail = json.loads(one(conn, "SELECT value FROM settings WHERE key = 'gmail'")["value"])
    assert gmail["keywords"][:10] == keywords and "prelim" in gmail["keywords"]
    assert one(conn, "SELECT last_sync_utc FROM sources")["last_sync_utc"] is None
    assert rows(conn, "SELECT * FROM blocks") == []


def test_migration_8_makes_kept_meal_rules_wellbeing_and_leaves_routines_out_of_load(tmp_path: Path) -> None:
    from friday.core.db import MIGRATIONS

    path = tmp_path / "old.db"
    old = sqlite3.connect(path, isolation_level=None)
    for name in sorted(p.name for p in MIGRATIONS.glob("00[1-7]_*.sql")):
        old.executescript((MIGRATIONS / name).read_text())
    old.execute("PRAGMA user_version = 7")
    kept = [{"type": "elastic_shortfall", "name": "elastic_shortfall", "stage": None, "params": {}},
            {"type": "daily_load", "name": "daily_load", "scope": None, "params": {}},
            {"type": "reserve", "name": "weekends", "scope": {"area": ["Work"]}, "params": {}}]  # fmt: skip
    old.execute(
        "INSERT INTO settings (key, value, version, updated_utc) VALUES ('rules', ?, 1, 'x')", [json.dumps(kept)]
    )
    old.close()
    conn = connect(path)
    rules = {r["name"]: r for r in json.loads(one(conn, "SELECT value FROM settings WHERE key = 'rules'")["value"])}
    assert rules["elastic_shortfall"]["stage"] is None and rules["elastic_minimum"]["stage"] == "wellbeing"
    assert rules["daily_load"]["scope"] == {"except_preset": ["Routine"]}
    assert rules["weekends"]["scope"] == {"area": ["Work"]}  # one you scoped yourself stays yours


def test_migration_20_prices_meals_kept_always_above_lateness(tmp_path: Path) -> None:
    # 30 Oct: "i put having lunch and dinner as a must and it didn't schedule that": the rule saved as Always had
    # Strongly's price. Only a meals rule read as Always gets the new one.
    from friday.core.db import MIGRATIONS
    from friday.core.rule_text import MEAL_ALWAYS, MEAL_KEPT

    path = tmp_path / "old.db"
    old = sqlite3.connect(path, isolation_level=None)
    for name in sorted(p.name for p in MIGRATIONS.glob("0[01][0-9]_*.sql")):
        old.executescript((MIGRATIONS / name).read_text())
    old.execute("PRAGMA user_version = 19")
    kept = {"type": "elastic_shortfall", "stage": "deadlines", "params": {"steep": MEAL_KEPT, "gentle": 0.0}}
    rules = [{**kept, "name": "you:meals"}, {**kept, "name": "you:dinner"}, {"type": "late_work", "name": "late_work"}]
    meals = {"kind": "meals_kept", "events": ["lunch", "dinner"]}
    readings = {
        "you:meals": {"reading": meals, "strength": "Always"},
        "you:dinner": {"reading": meals, "strength": "Strongly"},
    }
    old.execute(
        "INSERT INTO settings (key, value, version, updated_utc) VALUES ('rules', ?, 1, 'x')", [json.dumps(rules)]
    )
    old.execute("INSERT INTO kv (key, value) VALUES ('rule_readings', ?)", [json.dumps(readings)])
    old.close()
    conn = connect(path)
    after = {r["name"]: r for r in json.loads(one(conn, "SELECT value FROM settings WHERE key = 'rules'")["value"])}
    assert after["you:meals"]["params"]["steep"] == MEAL_ALWAYS
    assert after["you:dinner"]["params"]["steep"] == MEAL_KEPT
    assert after["late_work"] == {"type": "late_work", "name": "late_work"}


def test_migration_22_marks_the_tour_offered_for_anyone_already_set_up(tmp_path: Path) -> None:
    # 31 Oct: "make sure that when the initialization screen gets merged into the main, that it doesn't run every time"
    from friday.core.db import MIGRATIONS

    path = tmp_path / "old.db"
    old = sqlite3.connect(path, isolation_level=None)
    for name in sorted(p.name for p in MIGRATIONS.glob("0[0-2][0-9]_*.sql") if int(p.name[:3]) <= 21):
        old.executescript((MIGRATIONS / name).read_text())
    old.execute("PRAGMA user_version = 21")
    old.execute("INSERT INTO kv (user_id, key, value) VALUES (1, 'setup_done', 'true')")
    old.close()
    conn = connect(path)
    assert one(conn, "SELECT value FROM kv WHERE key = 'tour_offered'")["value"] == "true"


def test_migration_24_makes_events_read_as_midnight_to_eleven_fifty_nine_whole_days(tmp_path: Path) -> None:
    # 3 Nov: "don't make full day events actually look like they take the full day"
    from friday.core.db import MIGRATIONS

    path = tmp_path / "old.db"
    old = sqlite3.connect(path, isolation_level=None)
    for name in sorted(p.name for p in MIGRATIONS.glob("0[0-2][0-9]_*.sql") if int(p.name[:3]) <= 23):
        old.executescript((MIGRATIONS / name).read_text())
    old.execute("PRAGMA user_version = 23")
    columns = "(title, when_kind, amount, shape, start_utc, end_utc, blocks_time, created_utc, updated_utc)"
    old.executemany(
        f"INSERT INTO items {columns} VALUES (?, 'fixed', 'fixed', 'split', ?, ?, 1, 'x', 'x')",
        [
            ("Birthday", "2026-11-05T05:00Z", "2026-11-06T04:59Z"),
            ("Two days", "2026-11-05T05:00Z", "2026-11-07T04:59Z"),
            ("Dentist", "2026-11-05T15:00Z", "2026-11-05T16:00Z"),
            ("Overnight", "2026-11-05T05:00Z", "2026-11-06T05:00Z"),
        ],
    )
    birthday = {"title": "Birthday", "when": "fixed", "blocks_time": True, "length_min": 1439}
    lecture = {"title": "Lecture", "when": "fixed", "blocks_time": True, "length_min": 75}
    old.executemany(
        "INSERT INTO series (template, rrule, dtstart_local, created_utc, updated_utc) VALUES (?, ?, ?, 'x', 'x')",
        [
            (json.dumps(birthday), "FREQ=YEARLY", "2026-11-05T00:00"),
            (json.dumps(lecture), "FREQ=WEEKLY", "2026-11-05T10:00"),
        ],
    )
    old.close()
    conn = connect(path)
    found = [json.loads(r["template"]) for r in rows(conn, "SELECT template FROM series")]
    templates = {t["title"]: t for t in found}
    assert templates["Birthday"]["length_min"] == 1440 and templates["Birthday"]["blocks_time"] is False
    assert templates["Lecture"] == lecture
    got = {r["title"]: (r["end_utc"], r["blocks_time"]) for r in rows(conn, "SELECT * FROM items")}
    assert got["Birthday"] == ("2026-11-06T05:00Z", 0)
    assert got["Two days"] == ("2026-11-07T05:00Z", 0)
    assert got["Dentist"] == ("2026-11-05T16:00Z", 1)
    assert got["Overnight"] == ("2026-11-06T05:00Z", 1)


def migrated_from(tmp_path: Path, version: int, settings: dict[str, object]) -> sqlite3.Connection:
    from friday.core.db import MIGRATIONS

    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "old.db"
    old = sqlite3.connect(path, isolation_level=None)
    for name in sorted(p.name for p in MIGRATIONS.glob("0[0-9][0-9]_*.sql") if int(p.name[:3]) <= version):
        old.executescript((MIGRATIONS / name).read_text())
    old.execute(f"PRAGMA user_version = {version}")
    for key, value in settings.items():
        old.execute("INSERT INTO settings (key, value, version, updated_utc) VALUES (?, ?, 1, 'x')",
                    [key, json.dumps(value)])  # fmt: skip
    old.close()
    return connect(path)


def test_migration_27_gives_saved_rules_one_course_for_a_stretch(tmp_path: Path) -> None:
    conn = migrated_from(tmp_path, 26, {"rules": [{"type": "chunk_cost", "name": "chunk_cost", "weight": 10}]})
    rules = json.loads(one(conn, "SELECT value FROM settings WHERE key = 'rules'")["value"])
    assert [r["name"] for r in rules][:2] == ["chunk_cost", "same_course"] and rules[1]["weight"] == 2


def test_no_migration_hands_on_a_list_it_made_as_text() -> None:
    """25 Dec, GitHub's checks: on SQLite 3.54 what json_group_array makes in a subquery is text by the time json_set
    gets it, so a list of categories became one string. json(...) around it says it's a list, on every SQLite."""
    bare = re.compile(r",\s*\(\s*SELECT\s+json_", re.I)
    assert bare.search("json_set(value, '$.a', (\n  SELECT json_group_array(x) FROM t))"), "what it looks for"
    assert not bare.search("json_set(value, '$.a', json((SELECT json_group_array(x) FROM t)))")
    assert [path.name for path in sorted(db.MIGRATIONS.glob("*.sql")) if bare.search(path.read_text())] == []


@pytest.mark.usefixtures("each_sqlite")
def test_migration_38_reads_a_final_as_an_exam_where_the_pattern_is_still_the_starter_one(tmp_path: Path) -> None:
    from friday.core.calendars import STARTER_CATEGORIES

    old = r"\b(exams?|prelims?|midterms?|quiz(?:zes)?|final exams?|finals|deadline|due)\b"
    exam = {"name": "Exam", "slug": "exam", "color": "red", "pattern": old, "note": None}
    club = {"name": "Clubs", "slug": "club", "color": "orange", "pattern": "club", "note": None}
    unchanged = migrated_from(tmp_path / "a", 37, {"categories": {"categories": [club, exam], "filter": None}})
    got = json.loads(one(unchanged, "SELECT value FROM settings WHERE key = 'categories'")["value"])["categories"]
    assert got == [club, exam | {"pattern": STARTER_CATEGORIES[0].pattern}]
    edited = {"categories": [exam | {"pattern": old.replace("deadline|", "")}, club], "filter": None}
    kept = migrated_from(tmp_path / "b", 37, {"categories": edited})
    assert json.loads(one(kept, "SELECT value FROM settings WHERE key = 'categories'")["value"]) == edited


@pytest.mark.usefixtures("each_sqlite")
def test_migration_28_gives_an_empty_category_list_the_starter_set_and_keeps_yours(tmp_path: Path) -> None:
    from friday.core.calendars import STARTER_CATEGORIES

    empty = migrated_from(tmp_path / "a", 27, {"categories": {"categories": [], "filter": None}})
    got = json.loads(one(empty, "SELECT value FROM settings WHERE key = 'categories'")["value"])["categories"]
    assert got == [c.model_dump(mode="json") for c in STARTER_CATEGORIES]  # the SQL kept in step with the code
    mine = {"categories": [{"name": "Clubs", "slug": "club", "color": "orange", "pattern": "club", "note": None}]}
    kept = migrated_from(tmp_path / "b", 27, {"categories": mine})
    assert json.loads(one(kept, "SELECT value FROM settings WHERE key = 'categories'")["value"]) == mine


# 22 Nov (H236): two lines of versions at once. A fix's migration for everyone (say 044_fix) reaches test users whose
# line already ran its own 044 and 045: it still runs for them, once, though its number is below theirs.
def test_a_migration_numbered_below_one_already_run_still_runs_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "migrations"
    folder.mkdir()
    for path in db.MIGRATIONS.glob("*.sql"):
        (folder / path.name).write_text(path.read_text())
    (folder / "900_test_line.sql").write_text("CREATE TABLE test_line (x INTEGER) STRICT;\n")
    (folder / "901_test_line_more.sql").write_text("CREATE TABLE test_line_more (x INTEGER) STRICT;\n")
    monkeypatch.setattr(db, "MIGRATIONS", folder)
    connect(tmp_path / "friday.db").close()  # a test user's Friday, ahead
    (folder / "900_fix_for_everyone.sql").write_text("CREATE TABLE fixed (x INTEGER) STRICT;\n")
    conn = connect(tmp_path / "friday.db")  # the test line with the fix merged in
    assert conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'fixed'").fetchone() is not None
    assert schema_version(conn) == 901
    conn.close()
    connect(tmp_path / "friday.db").close()  # and only once


def test_a_database_from_before_counts_every_migration_up_to_its_version_as_run(tmp_path: Path) -> None:
    connect(tmp_path / "friday.db").close()
    old = sqlite3.connect(tmp_path / "friday.db", isolation_level=None)
    old.execute("DROP TABLE schema_migrations")  # as every database was before 22 Nov
    old.close()
    conn = connect(tmp_path / "friday.db")  # 001 isn't run again: it would fail on tables already there
    ran = {r[0] for r in conn.execute("SELECT name FROM schema_migrations")}
    assert ran == {p.name for p in db.MIGRATIONS.glob("*.sql")}


def test_migration_50_lets_a_write_move_an_event_and_keeps_every_write_waiting_or_done(tmp_path: Path) -> None:
    """11 Dec (event_calendar): the queue is made again to take 'move'; what was queued and what was written stay."""
    from friday.core.db import MIGRATIONS

    path = tmp_path / "old.db"
    old = sqlite3.connect(path, isolation_level=None)
    for name in sorted(p.name for p in MIGRATIONS.glob("0[0-4][0-9]_*.sql")):
        old.executescript((MIGRATIONS / name).read_text())
    old.execute("PRAGMA user_version = 49")
    item = add_item(old)
    old.executescript(
        f"""
        INSERT INTO event_writes (id, user_id, item_id, op, calendar_id, rule, queued_utc, tries, error, done_utc)
        VALUES (1, 1, {item}, 'save', 'Work@group', NULL, '2026-12-10T14:00Z', 0, NULL, '2026-12-10T14:01Z'),
               (2, 1, {item}, 'end_repeat', NULL, 'UNTIL=20261231', '2026-12-11T09:00Z', 2, 'rate limited', NULL);
        """
    )
    old.close()
    conn = connect(path)
    assert schema_version(conn) == 62
    was = "id, user_id, item_id, op, calendar_id, rule, queued_utc, tries, error, done_utc"
    kept = [tuple(r) for r in conn.execute(f"SELECT {was} FROM event_writes ORDER BY id")]
    written = (1, 1, item, "save", "Work@group", None, "2026-12-10T14:00Z", 0, None, "2026-12-10T14:01Z")
    waiting = (2, 1, item, "end_repeat", None, "UNTIL=20261231", "2026-12-11T09:00Z", 2, "rate limited", None)
    assert kept == [written, waiting]
    conn.execute("INSERT INTO event_writes (item_id, op, calendar_id, queued_utc) VALUES (?, 'move', '', 'x')", [item])
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO event_writes (item_id, op, queued_utc) VALUES (?, 'copy', 'x')", [item])
    assert "event_writes_pending" in {r["name"] for r in rows(conn, "PRAGMA index_list(event_writes)")}


def test_migration_54_forgets_the_shares_kinds_were_planned_at_and_nothing_else(tmp_path: Path) -> None:
    """22 Dec: "Assignment at 75%", said yes to in the Inbox, went on planning short lengths the page never showed."""
    from friday.core.db import MIGRATIONS

    path = tmp_path / "old.db"
    old = sqlite3.connect(path, isolation_level=None)
    for name in sorted(p.name for p in MIGRATIONS.glob("*.sql") if p.name < "054"):
        old.executescript((MIGRATIONS / name).read_text())
    old.execute("PRAGMA user_version = 53")
    kept = {
        "learned_durations_wanted": "false",
        "learned_durations_since": '"2026-12-01T09:00Z"',
        "learned_energy": "{}",
    }
    gone = {"length_shares": '{"Assignment": 0.75}', "learned_durations": '{"model": {}}'}
    for key, value in (kept | gone).items():
        old.execute("INSERT INTO kv (user_id, key, value) VALUES (1, ?, ?)", [key, value])
    old.close()
    conn = connect(path)
    assert schema_version(conn) == 62
    assert {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM kv")} == kept


# Two Fridays opening the database at the same moment, right after an update (23 Dec, the audit: the app's server and an
# assistant's `fridayd mcp` at login: both ran the new migration, and one stopped with a database error).


def at_version(path: Path, monkeypatch: pytest.MonkeyPatch, number: int) -> None:
    """A database as the version before `number` left it."""
    real = db.MIGRATIONS

    class Older:
        def glob(self, pattern: str) -> list[Path]:
            return [p for p in real.glob(pattern) if db.number_of(p) < number]

    monkeypatch.setattr(db, "MIGRATIONS", Older())
    connect(path).close()
    monkeypatch.setattr(db, "MIGRATIONS", real)


@pytest.mark.parametrize("number", [1, 50, 54, 56])
def test_a_migration_another_friday_ran_meanwhile_isnt_run_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, number: int
) -> None:
    path = tmp_path / "friday.db"
    at_version(path, monkeypatch, number)
    read_text, first = Path.read_text, [True]

    def other_first(self: Path, *args: object, **kwargs: object) -> str:
        if self.suffix == ".sql" and first:  # it has seen what's still to run; the other runs all of it now
            first.clear()
            connect(path).close()
        return read_text(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", other_first)
    conn = connect(path)
    assert schema_version(conn) == 62
    ran = [r["name"] for r in rows(conn, "SELECT name FROM schema_migrations")]
    assert len(ran) == len(set(ran)) == len(list(db.MIGRATIONS.glob("*.sql")))


def test_a_migration_that_fails_by_itself_still_stops_friday(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    broken = tmp_path / "migrations"
    broken.mkdir()
    (broken / "001_first.sql").write_text("CREATE TABLE users (id INTEGER PRIMARY KEY) STRICT;")
    (broken / "002_bad.sql").write_text("INSERT INTO users (id) VALUES (1), (1);")
    monkeypatch.setattr(db, "MIGRATIONS", broken)
    with pytest.raises(sqlite3.IntegrityError, match=r"users\.id"):
        connect(tmp_path / "friday.db")


def test_an_old_database_opened_twice_at_once_notes_what_it_ran_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One from before the names were kept (H236): both fill them in from its number."""
    path = tmp_path / "friday.db"
    at_version(path, monkeypatch, 54)
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute("DELETE FROM schema_migrations")
    conn.close()
    real, first = db.transaction, [True]

    def other_first(conn: sqlite3.Connection):  # type: ignore[no-untyped-def]
        if first:
            first.clear()
            connect(path).close()
        return real(conn)

    monkeypatch.setattr(db, "transaction", other_first)
    assert schema_version(connect(path)) == 62


def test_a_number_of_a_change_to_a_calendar_is_never_given_twice(conn: sqlite3.Connection) -> None:
    """24 Dec, the audit: the answer for one taken back was taken for the next one's, which had its number."""
    queue = "INSERT INTO event_writes (item_id, op, queued_utc) VALUES (?, 'save', 'x')"
    item = add_item(conn)
    first = conn.execute(queue, [item]).lastrowid
    conn.execute("DELETE FROM event_writes")
    assert conn.execute(queue, [item]).lastrowid == (first or 0) + 1


def test_migration_58_reads_an_event_far_ahead_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """24 Dec, the audit: one made here past the weeks a calendar is read had been set aside as gone from it."""
    path, every = tmp_path / "old.db", db.MIGRATIONS
    before = tmp_path / "before"
    before.mkdir()
    for file in every.glob("*.sql"):
        if db.number_of(file) < 58:
            (before / file.name).write_text(file.read_text())
    monkeypatch.setattr(db, "MIGRATIONS", before)
    old = connect(path)
    kinds = {"gcal": 0, "ics": 0}
    for kind in kinds:
        source = "INSERT INTO sources (user_id, kind, name) VALUES (1, ?, ?)"
        kinds[kind] = old.execute(source, [kind, kind]).lastrowid or 0

    def event(name: str, starts: str, kind: str = "gcal", item: str = "todo", tied: str = "accepted") -> int:
        its = add_item(old, title=name, when_kind="fixed", status=item, start_utc=starts, end_utc=starts)
        raw = old.execute("INSERT INTO raw_inputs (user_id, source_id, external_id, received_utc, content_hash, title, "
                          "content, status) VALUES (1, ?, ?, ?, '', ?, '{}', 'ignored')",
                          [kinds[kind], name, NOW, name]).lastrowid  # fmt: skip
        suggested = "INSERT INTO suggestions (user_id, raw_input_id, command, input, status, created_utc, item_id) "
        old.execute(f"{suggested} VALUES (1, ?, 'add', '{{}}', ?, ?, ?)", [raw, tied, NOW, its])
        return raw or 0

    event("Conference", "2999-02-10T14:00Z")
    event("Last year's", "2020-02-10T14:00Z")
    event("A link's", "2999-02-10T14:00Z", kind="ics")
    event("Deleted here", "2999-02-10T14:00Z", item="dropped")
    event("Let go of", "2999-02-10T14:00Z", tied="superseded")
    asked = event("Kept when asked", "2999-02-10T14:00Z")
    old.execute("INSERT INTO suggestions (user_id, raw_input_id, command, input, status, created_utc) "
                "VALUES (1, ?, 'drop', '{}', 'rejected', ?)", [asked, NOW])  # fmt: skip
    old.close()
    monkeypatch.setattr(db, "MIGRATIONS", every)
    found = rows(connect(path), "SELECT title FROM raw_inputs WHERE status = 'extracted'")
    assert [r["title"] for r in found] == ["Conference"]


def test_migration_61_leaves_what_was_brought_as_it_was_with_nothing_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """24 Dec, change 7: how much work an assignment's instructions say has a place on what brought it."""
    path = tmp_path / "old.db"
    at_version(path, monkeypatch, 61)
    old = sqlite3.connect(path, isolation_level=None)
    source = old.execute("INSERT INTO sources (user_id, kind, name) VALUES (1, 'canvas', 'Canvas')").lastrowid
    old.execute("INSERT INTO raw_inputs (source_id, external_id, received_utc, content_hash, title, content, status) "
                "VALUES (?, 'assignment:7', ?, 'h', 'PSET 4', 'PSET 4', 'extracted')", [source, NOW])  # fmt: skip
    before = [tuple(r) for r in old.execute("SELECT * FROM raw_inputs")]
    old.close()
    conn = connect(path)
    assert schema_version(conn) == 62
    assert [tuple(r) for r in conn.execute("SELECT * FROM raw_inputs")] == [(*r, None) for r in before]


def test_migration_62_leaves_a_friday_on_its_own_as_it_was(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """25 Dec, change 1: until it has other devices nothing is kept for them, and a change waiting for a calendar is
    still its own to send."""
    path = tmp_path / "old.db"
    at_version(path, monkeypatch, 62)
    old = sqlite3.connect(path, isolation_level=None)
    old.execute("INSERT INTO items (title, when_kind, amount, shape, created_utc, updated_utc) VALUES ('Chess', "
                "'fixed', 'fixed', 'one_sitting', ?, ?)", [NOW, NOW])  # fmt: skip
    old.execute("INSERT INTO event_writes (item_id, op, calendar_id, queued_utc) VALUES (1, 'save', 'w', ?)", [NOW])
    before = [tuple(r) for r in old.execute("SELECT * FROM event_writes")]
    old.close()
    conn = connect(path)
    assert schema_version(conn) == 62
    # whose it is and what it took: nothing yet
    assert [tuple(r) for r in conn.execute("SELECT * FROM event_writes")] == [(*r, None, None) for r in before]
    for table in ("numbered", "in_step", "touched", "event_places", "cards"):
        assert rows(conn, f"SELECT * FROM {table}") == []
    assert [r["name"] for r in rows(conn, "SELECT * FROM among")] == ["own"]  # what its new events' ids are made of
