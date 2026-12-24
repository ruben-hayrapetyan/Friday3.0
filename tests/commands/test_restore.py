"""Going back to a backup (tests/features.toml: backups; 24 Dec, the user's answer: "Restore" in Settings →
Integrations). The most dangerous thing Friday does, on made-up data: what's listed and what a look says; that all of
it comes back, and today again after; that a file that isn't a whole backup of this Friday's or an older one is
refused; that cut off anywhere, or with the disk full, nothing has changed; and what stays as it is now: who may open
Friday, the AI, what went to your calendars."""

import json
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from friday.commands.backups import CHOSEN, backup
from friday.core import db
from friday.core.db import connect
from friday.core.items import FieldError
from friday.integrations import sync as integrations
from friday.server.jobs import nightly, record
from friday.server.mcp import HIDDEN
from tests.commands.helpers import TZ, App, new_app, with_claude

NIGHT = "2026-10-20T03:30"  # Tuesday's, the backup most tests go back to
MORNING = "2026-10-20T09:00"
HERE = Path(__file__)


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def folder(app: App) -> Path:
    file = next(r["file"] for r in app.conn.execute("PRAGMA database_list") if r["name"] == "main")
    return Path(file).parent / "backups"


def night(app: App, at: str = NIGHT) -> str:
    """The night's pass, as far as the backup: it knows its time by when Friday's jobs last went round."""
    app.at(at)
    record(app.conn, "config", app.now_utc, 1, None)
    return backup(app.conn, folder(app), 14, date.fromisoformat(at[:10])).name


def titles(app: App, status: str = "todo") -> list[str]:
    return sorted(i["title"] for i in app.table("items") if i["status"] == status and i["user_id"] == 1)


def add(app: App, title: str, **fields: Any) -> int:
    return app.do("add", title=title, **fields)["item"]["id"]


def dump(app: App) -> dict[str, list[tuple]]:
    """Everything in the database, table by table."""
    names = [r[0] for r in app.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return {t: sorted(map(repr, map(tuple, app.conn.execute(f"SELECT * FROM {t}")))) for t in sorted(names)}


class TestWhatThereIs:
    def test_the_nights_kept_by_their_day_and_time_newest_first(self, tmp_path: Path) -> None:
        app = new_app(tmp_path, now="2026-10-17T09:00")
        for at in ("2026-10-18T03:30", "2026-10-19T03:30", NIGHT):
            night(app, at)
        app.at(MORNING)
        found = app.do("backups")
        assert [b["name"] for b in found["backups"]] == [
            "last night, 3:30am",
            "Mon, Oct 19, 3:30am",
            "Sun, Oct 18, 3:30am",
        ]
        assert [b["file"] for b in found["backups"]][0] == "friday-2026-10-20.db"
        assert (found["restored"], found["come_back"]) == (None, None)

    def test_a_backup_made_when_the_computer_woke_is_todays(self, app: App) -> None:
        night(app, "2026-10-20T08:10")
        app.at(MORNING)
        assert [b["name"] for b in app.do("backups")["backups"]] == ["today, 8:10am"]

    def test_one_from_another_year_says_which(self, tmp_path: Path) -> None:
        app = new_app(tmp_path, now="2025-12-30T09:00")
        night(app, "2025-12-31T03:30")
        app.at("2026-01-02T09:00")
        assert [b["name"] for b in app.do("backups")["backups"]] == ["Wed, Dec 31, 2025, 3:30am"]

    def test_looking_changes_nothing_and_leaves_no_file(self, app: App) -> None:
        file = night(app)
        app.at(MORNING)
        before, files = dump(app), sorted(p.name for p in folder(app).iterdir())
        bytes_before = (folder(app) / file).read_bytes()
        app.do("backups")
        app.do("backup_look", file=file)
        assert dump(app) == before and sorted(p.name for p in folder(app).iterdir()) == files
        assert (folder(app) / file).read_bytes() == bytes_before


class TestWhatGoes:
    def said(self, app: App, file: str) -> str:
        return app.do("backup_look", file=file)["said"]

    def test_the_counts_are_what_you_did_since(self, app: App) -> None:
        old = [add(app, f"Old {n}") for n in range(4)]
        app.do("done", id=old[0])  # before the backup: not since
        file = night(app)
        app.at(MORNING)
        for n in range(6):
            add(app, f"New {n}")
        for i in old[1:]:
            app.do("done", id=i)
        app.do("done", id=add(app, "New and done"))
        assert self.said(app, file) == "What you did since then goes: 7 to-dos added, 4 ticked off."

    def test_what_you_took_back_isnt_counted(self, app: App) -> None:
        essay = add(app, "Essay")
        file = night(app)
        app.at(MORNING)
        gone = add(app, "Gone again")
        app.do("undo", command_id=app.results[-1].command_id)
        kept = add(app, "Dropped")
        app.do("drop", id=kept)
        app.do("done", id=essay)
        app.do("reopen", id=essay)
        said = self.said(app, file)
        assert "added" not in said and "ticked off" not in said
        assert gone  # the number it had

    def test_nothing_since_is_said_plainly(self, app: App) -> None:
        file = night(app)
        app.at(MORNING)
        look = app.do("backup_look", file=file)
        assert look["nothing"] is True and look["said"] == "You did nothing since then, so nothing of yours goes."
        assert look["name"] == "last night, 3:30am"

    def test_fridays_own_work_isnt_yours(self, app: App) -> None:
        file = night(app)
        app.at(MORNING)
        app.actor = "job"
        add(app, "Made by a job")
        app.actor = "sync:Classes"
        add(app, "Read from a calendar", when="fixed", start="2026-10-21T10:00", end="2026-10-21T11:00")
        app.actor = "you"
        assert app.do("backup_look", file=file)["nothing"] is True

    def test_a_project_is_one_and_other_changes_are_said_too(self, app: App) -> None:
        essay = add(app, "Essay")
        file = night(app)
        app.at(MORNING)
        project = add(app, "Thesis")
        add(app, "Outline", parent_id=project)
        add(app, "Poker night", when="fixed", start="2026-10-21T19:00", end="2026-10-21T22:00")
        app.do("edit", id=essay, title="Long essay")
        app.do("settings_set", key="clock", value="24h")
        assert self.said(app, file) == (
            "What you did since then goes: 2 to-dos added, 1 event added only in Friday, 2 other changes."
        )

    def test_done_by_an_assistant_or_from_the_phone_or_the_command_line_is_yours(self, app: App) -> None:
        file = night(app)
        app.at(MORNING)
        for actor in ("cli", "phone", "mcp:claude"):
            app.actor = actor
            add(app, f"By {actor}")
        app.actor = "you"
        assert self.said(app, file) == "What you did since then goes: 3 to-dos added."


class TestThereAndBack:
    def test_everything_is_as_it_was_and_then_as_it_is_today_again(self, app: App) -> None:
        essay = add(app, "Essay", due="2026-10-23T17:00")
        app.do("start", id=essay)
        app.at("2026-10-19T10:00").do("stop")
        app.do("replan")
        file = night(app)
        was = {t: rows for t, rows in dump(app).items() if t not in NOT_THE_SAME}
        app.at(MORNING)
        add(app, "Call the bank")
        app.do("done", id=essay)
        app.do(
            "settings_set", key="daily_cap", value=dict.fromkeys(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), 4)
        )
        app.do("replan")
        today = {t: rows for t, rows in dump(app).items() if t not in NOT_THE_SAME}

        out = app.do("backup_restore", file=file)
        assert out["message"] == "Friday is as it was last night, 3:30am."
        assert titles(app) == ["Essay"] and titles(app, "done") == []
        assert as_was(dump(app), was)
        found = app.do("backups")
        assert (found["restored"], found["come_back"]) == ("last night, 3:30am", out["come_back"])
        assert [b["name"] for b in found["backups"] if b["before"]] == ["today, 9am"]

        app.at("2026-10-20T09:05")
        back = app.do("backup_restore", file=out["come_back"])
        assert back["message"] == "Friday is as it was today, 9am." and back["come_back"] is None
        assert titles(app) == ["Call the bank"] and titles(app, "done") == ["Essay"]
        assert as_was(dump(app), today)
        assert app.do("backups")["come_back"] is None  # it's today: nothing to come back to

    def test_friday_goes_on_from_there(self, app: App) -> None:
        essay = add(app, "Essay", due="2026-10-23T17:00")
        file = night(app)
        app.at(MORNING)
        add(app, "Call the bank")
        app.do("replan")
        app.do("backup_restore", file=file)
        app.do("replan")
        assert {b["item_id"] for b in app.do("plan")["blocks"] if b["item_id"]} == {essay}
        made = add(app, "Laundry")
        app.do("done", id=made)
        app.do("undo", command_id=app.results[-1].command_id)
        app.do("undo", command_id=app.results[-3].command_id)  # adding it
        assert titles(app) == ["Essay"]

    def test_the_backup_itself_isnt_touched_and_nothing_is_left_beside_it(self, app: App) -> None:
        file = night(app)
        whole = (folder(app) / file).read_bytes()
        app.at(MORNING)
        add(app, "Call the bank")
        out = app.do("backup_restore", file=file)
        assert (folder(app) / file).read_bytes() == whole
        assert sorted(p.name for p in folder(app).iterdir()) == sorted([file, out["come_back"]])

    def test_one_night_after_another_with_nothing_between_today_is_still_the_first(self, app: App) -> None:
        older = night(app, "2026-10-19T09:30")
        add(app, "Monday's")
        file = night(app)
        app.at(MORNING)
        add(app, "Today's")
        first = app.do("backup_restore", file=file)["come_back"]
        app.at("2026-10-20T09:01")
        assert app.do("backup_restore", file=older)["come_back"] == first
        assert titles(app) == []
        app.do("backup_restore", file=first)
        assert titles(app) == ["Monday's", "Today's"]

    def test_with_something_done_between_today_is_that(self, app: App) -> None:
        older = night(app, "2026-10-19T09:30")
        file = night(app)
        app.at(MORNING)
        first = app.do("backup_restore", file=file)["come_back"]
        app.at("2026-10-20T10:00")
        add(app, "Done since")
        second = app.do("backup_restore", file=older)["come_back"]
        assert second != first
        app.do("backup_restore", file=second)
        assert titles(app) == ["Done since"]

    def test_tomorrow_theres_no_coming_back_to_today_but_its_in_the_list(self, app: App) -> None:
        file = night(app)
        app.at(MORNING)
        kept = app.do("backup_restore", file=file)["come_back"]
        app.at("2026-10-21T09:00")
        found = app.do("backups")
        assert found["come_back"] is None and kept in [b["file"] for b in found["backups"]]

    def test_in_the_evening_its_still_today(self, app: App) -> None:
        """9pm in New York is tomorrow in UTC."""
        file = night(app)
        app.at(MORNING)
        app.do("backup_restore", file=file)
        assert app.at("2026-10-20T21:00").do("backups")["restored"] == "last night, 3:30am"

    def test_a_new_friday_takes_an_old_ones_file(self, app: App, tmp_path: Path) -> None:
        """A new computer: Friday there has nothing yet, not even a time zone."""
        add(app, "Essay")
        file = night(app)
        (tmp_path / "new").mkdir()
        new = App(connect(tmp_path / "new" / "friday.db"), app.at(MORNING).now_utc)
        (tmp_path / "new" / "backups").mkdir()
        shutil.copyfile(folder(app) / file, tmp_path / "new" / "backups" / CHOSEN)
        assert new.do("backup_look", file=CHOSEN)["nothing"] is True
        new.do("backup_restore", file=CHOSEN)
        assert titles(new) == ["Essay"] and new.do("settings")["time"]["timezone"] == TZ


# What a restore changes of itself: the numbers past both, the mark, that the calendars are to be read, the jobs' times
NOT_THE_SAME = {"kv", "settings", "sqlite_sequence", "job_runs"}


def as_was(now: dict[str, list], was: dict[str, list]) -> bool:
    """The same rows, but for the last number given, kept as a row of nobody's (user 0)."""
    for table, rows in was.items():
        extra = [r for r in now[table] if r not in rows]
        assert [r for r in rows if r not in now[table]] == [], table
        assert len(extra) <= 1 and all(r.split(", ")[1] == "0" for r in extra), (table, extra)
    return True


class TestRefused:
    def refused(self, app: App, make: Callable[[Path], None]) -> str:
        path = folder(app)
        path.mkdir(exist_ok=True)
        make(path / CHOSEN)
        before = dump(app)
        with pytest.raises(FieldError) as looked:
            app.do("backup_look", file=CHOSEN)
        with pytest.raises(FieldError) as restored:
            app.do("backup_restore", file=CHOSEN)
        assert str(looked.value) == str(restored.value) and dump(app) == before
        assert looked.value.field == "file"  # which the page leaves out of the words
        assert [p.name for p in path.iterdir() if p.name.startswith(("before-", "restoring"))] == []
        return str(looked.value).removeprefix("file: ")

    def test_a_file_thats_no_database(self, app: App) -> None:
        assert self.refused(app, lambda p: p.write_text("My essay\n" * 100)) == "That file isn't a backup of Friday's"

    def test_an_empty_file(self, app: App) -> None:
        assert self.refused(app, lambda p: p.touch()) == "That file isn't a backup of Friday's"

    def test_another_programs_database(self, app: App) -> None:
        def make(path: Path) -> None:
            other = sqlite3.connect(path)
            other.execute("CREATE TABLE songs (name TEXT)")
            other.commit()
            other.close()

        assert self.refused(app, make) == "That file isn't a backup of Friday's"

    @pytest.mark.parametrize("part", [0.3, 0.9])
    def test_one_cut_short(self, app: App, part: float) -> None:
        for n in range(60):
            add(app, f"To-do {n}", notes="x" * 900)

        def make(path: Path) -> None:
            whole = (folder(app) / night(app)).read_bytes()
            path.write_bytes(whole[: int(len(whole) * part)])

        assert "damaged" in self.refused(app, make)

    def test_one_with_a_page_overwritten(self, app: App) -> None:
        for n in range(60):
            add(app, f"To-do {n}", notes="x" * 900)

        def make(path: Path) -> None:
            whole = bytearray((folder(app) / night(app)).read_bytes())
            for page in range(8, len(whole) // 4096, 3):
                whole[page * 4096 : page * 4096 + 200] = b"\xff" * 200
            path.write_bytes(whole)

        assert "damaged" in self.refused(app, make)

    def test_a_newer_fridays(self, app: App) -> None:
        def make(path: Path) -> None:
            shutil.copyfile(folder(app) / night(app), path)
            newer = sqlite3.connect(path)
            newer.execute("INSERT INTO schema_migrations (name) VALUES ('999_the_future.sql')")
            newer.commit()
            newer.close()

        said = self.refused(app, make)
        assert said == "That backup is from a newer Friday than this one. Update Friday, then go back to it"

    def test_one_with_something_that_runs_in_it(self, app: App) -> None:
        def make(path: Path) -> None:
            shutil.copyfile(folder(app) / night(app), path)
            odd = sqlite3.connect(path)
            odd.execute("CREATE TRIGGER t AFTER INSERT ON items BEGIN DELETE FROM kv; END")
            odd.commit()
            odd.close()

        assert self.refused(app, make) == "That file isn't a backup of Friday's"

    @pytest.mark.parametrize("file", ["friday-2020-01-01.db", "../friday.db", "/etc/hosts", "", "restoring.db"])
    def test_one_that_isnt_in_the_list(self, app: App, file: str) -> None:
        night(app)
        for ask in ("backup_look", "backup_restore"):
            with pytest.raises(FieldError, match="That backup isn't there any more"):
                app.do(ask, file=file)

    @pytest.mark.parametrize("actor", ["mcp:claude", "phone"])
    def test_no_assistant_and_no_phone_goes_back(self, app: App, actor: str) -> None:
        file = night(app)
        before = dump(app)
        app.actor = actor
        with pytest.raises(FieldError, match="Only you can do that|on your Mac, not on your phone"):
            app.do("backup_restore", file=file)
        assert dump(app) == before and {"backups", "backup_look", "backup_restore"} <= HIDDEN


class TestAnOlderFridays:
    @pytest.fixture
    def old(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        """A backup by a Friday of some months ago, before the last twenty migrations."""
        earlier = tmp_path / "migrations"
        earlier.mkdir()
        for path in sorted(db.MIGRATIONS.glob("*.sql"))[:-20]:
            shutil.copyfile(path, earlier / path.name)
        with monkeypatch.context() as then:
            then.setattr(db, "MIGRATIONS", earlier)
            made = connect(tmp_path / "old.db")
        made.execute(
            "INSERT INTO items (title, when_kind, amount, shape, created_utc, updated_utc) "
            "VALUES ('From long ago', 'anytime', 'open', 'one_sitting', '2026-08-01T10:00Z', '2026-08-01T10:00Z')"
        )
        setting = "INSERT INTO settings (key, value, version, updated_utc) VALUES (?, ?, 1, '2026-08-01T10:00Z')"
        for key, value in (("time", {"timezone": TZ}), ("clock", "12h")):
            made.execute(setting, [key, json.dumps(value)])
        made.execute("INSERT INTO command_log (at_utc, actor, command, input, result) "
                     "VALUES ('2026-08-01T10:00Z', 'you', 'add', '{}', '{}')")  # fmt: skip
        made.execute("PRAGMA journal_mode = DELETE")
        made.close()
        return tmp_path / "old.db"

    @pytest.mark.parametrize("names", [True, False])
    def test_is_brought_up_to_this_one(self, app: App, old: Path, names: bool) -> None:
        if not names:  # from before the migrations' names were kept: only their number says
            made = sqlite3.connect(old)
            made.execute("DROP TABLE schema_migrations")
            made.commit()
            made.close()
        add(app, "Today's")
        folder(app).mkdir()
        shutil.copyfile(old, folder(app) / CHOSEN)
        look = app.do("backup_look", file=CHOSEN)
        assert look["name"] == "Sat, Aug 1, 6am" and "1 to-do added" in look["said"]
        out = app.do("backup_restore", file=CHOSEN)
        assert titles(app) == ["From long ago"]
        assert [r[0] for r in app.conn.execute("PRAGMA integrity_check")] == ["ok"]
        add(app, "And on from there")
        app.do("backup_restore", file=out["come_back"])
        assert titles(app) == ["Today's"]
        assert (folder(app) / CHOSEN).read_bytes() == old.read_bytes() or not (folder(app) / CHOSEN).exists()


class TestCutOff:
    """Whenever it stops, all of Friday is as it was before, or as in the backup."""

    @pytest.fixture
    def ready(self, app: App) -> str:
        for n in range(30):
            add(app, f"Before {n}", notes="x" * 300)
        file = night(app)
        app.at(MORNING)
        add(app, "Since")
        return file

    def test_interrupted_at_any_moment(self, app: App, ready: str) -> None:
        before, stopped = dump(app), 0
        for steps in (1, 3, 10, 30, 100, 300, 1000, 2000, 3000, 4000, 6000):
            left = [steps]

            def stop(left: list[int] = left) -> int:
                left[0] -= 1
                return left[0] < 0

            app.conn.set_progress_handler(stop, 40)
            try:
                app.do("backup_restore", file=ready)
            except (FieldError, sqlite3.OperationalError):
                stopped += 1
                app.conn.set_progress_handler(None, 0)
                if app.conn.in_transaction:
                    app.conn.execute("ROLLBACK")
                assert dump(app) == before, steps
            finally:
                app.conn.set_progress_handler(None, 0)
        assert stopped >= 5
        app.do("backup_restore", file=ready)
        assert "Since" not in titles(app)

    def test_with_the_disk_full(self, app: App, ready: str) -> None:
        before = dump(app)
        pages = app.conn.execute("PRAGMA page_count").fetchone()[0]
        for more in (0, 1, 3):
            app.conn.execute(f"PRAGMA max_page_count = {pages + more}")
            try:
                app.do("backup_restore", file=ready)
            except FieldError as error:
                assert "Nothing has changed" in str(error) and "the disk is full" in str(error)
                assert dump(app) == before
            else:  # there was room enough after all
                assert "Since" not in titles(app)
                return

    def test_when_todays_cant_be_backed_up_nothing_goes(self, app: App, ready: str) -> None:
        before = dump(app)
        folder(app).chmod(0o500)
        try:
            with pytest.raises(FieldError, match="Nothing has changed"):
                app.do("backup_restore", file=ready)
        finally:
            folder(app).chmod(0o700)
        assert dump(app) == before

    @pytest.mark.parametrize("at", ["DELETE FROM main.items", "INSERT INTO main.kv", "COMMIT", "DETACH"])
    def test_killed_in_the_middle(self, app: App, tmp_path: Path, ready: str, at: str) -> None:
        """The process gone, as when the computer loses power: nothing of it runs after."""
        before = dump(app)
        app.conn.close()
        asked = [str(tmp_path / "friday.db"), ready, at, str(app.now_utc)]
        died = subprocess.run(
            [sys.executable, "-c", KILLED, *asked], cwd=HERE.parents[2], capture_output=True, text=True
        )
        assert died.returncode == 9, died.stderr
        app.conn = connect(tmp_path / "friday.db")
        assert [r[0] for r in app.conn.execute("PRAGMA integrity_check")] == ["ok"]
        if at == "DETACH":  # after the one write: as in the backup, whole
            assert "Since" not in titles(app) and len(titles(app)) == 30
        else:
            assert dump(app) == before
        app.do("backup_restore", file=ready)  # and what was left doesn't stand in the way
        assert "Since" not in titles(app)
        assert [p.name for p in folder(app).iterdir() if "restoring" in p.name or ".part" in p.name] == []


KILLED = """
import os, sys
from friday.commands.all import REGISTRY
from friday.commands.registry import run
from friday.core.db import connect
path, file, at, now = sys.argv[1:]
conn = connect(path)
conn.set_trace_callback(lambda said: os._exit(9) if said.startswith(at) else None)
run(conn, "backup_restore", {"file": file}, now_utc=int(now))
"""


class TestWhatStaysAsItIsNow:
    def test_who_may_open_friday(self, app: App) -> None:
        kept = app.do("token_add", name="Kept", scope="read")["token"]
        app.do("token_add", name="Taken back", scope="read-write")
        file = night(app)
        app.at(MORNING)
        app.do("token_remove", name="Taken back")
        app.do("token_add", name="New", scope="read")
        app.do("backup_restore", file=file)
        assert sorted(t["name"] for t in app.do("tokens")) == ["Kept", "New"] and kept

    def test_none_as_the_ai_stays_none_and_the_phone_stays_off(self, app: App) -> None:
        with_claude(app)
        app.do("phone_set", on=True)
        file = night(app)
        app.at(MORNING)
        app.do("settings_set", key="llm", value={"provider": "none"})
        app.do("phone_set", on=False)
        app.do("backup_restore", file=file)
        now = app.do("settings")
        assert now["llm"]["provider"] == "none" and now["phone"]["on"] is False

    def test_a_backup_from_before_there_was_none_doesnt_bring_claude_back(self, app: App) -> None:
        """An older backup is brought up to this version, which writes Claude down for whoever had it (059)."""
        file = night(app)
        path = folder(app) / file
        old = sqlite3.connect(path)
        old.execute("DELETE FROM schema_migrations WHERE name LIKE '059_%'")
        old.commit()
        old.close()
        app.at(MORNING).do("backup_restore", file=file)
        assert app.do("settings")["llm"]["provider"] == "none"

    def test_no_number_is_given_twice(self, app: App) -> None:
        """Another window, the phone or a calendar still knows a to-do that went by its number."""
        add(app, "Essay")
        file = night(app)
        app.at(MORNING)
        gone = [add(app, "Goes"), add(app, "Goes too")]
        command = app.results[-1].command_id or 0
        app.do("replan")
        plan, generation = app.do("status")["plan_id"], app.do("status")["generation"]
        version = app.do("status")["settings_version"]
        app.do("backup_restore", file=file)
        status = app.do("status")
        assert status["generation"] > generation and status["settings_version"] > version
        assert add(app, "New") > max(gone) and (app.results[-1].command_id or 0) > command
        app.do("replan")
        assert app.do("status")["plan_id"] > plan
        with pytest.raises(FieldError):
            app.do("done", id=gone[0])  # a tap from another window, on one that went

    def test_a_change_the_phone_made_isnt_made_again(self, app: App) -> None:
        file = night(app)
        app.at(MORNING)
        app.actor = "phone"
        app.full("add", payload={"title": "From the phone"}, idempotency_key="phone-1")
        app.actor = "you"
        app.do("backup_restore", file=file)
        app.actor = "phone"
        again = app.full("add", payload={"title": "From the phone"}, idempotency_key="phone-1")
        assert again.repeated and titles(app) == []

    def test_an_integrations_key_never_goes_to_another_with_its_number(
        self, app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Another computer's backup, whose third connection isn't this one's: keys are kept by that number."""
        monkeypatch.setattr(integrations, "secrets_path", lambda: tmp_path / "secrets.toml")
        source = "INSERT INTO sources (id, kind, name, config) VALUES (3, ?, ?, ?)"
        app.conn.execute(source, ["todoist", "Todoist", '{"account": "her"}'])
        app.conn.execute("INSERT INTO raw_inputs (source_id, external_id, received_utc, content_hash, content) "
                         "VALUES (3, 't1', '2026-10-19T10:00Z', 'h', '{}')")  # fmt: skip
        file = night(app)
        app.conn.execute("DELETE FROM sources")
        app.conn.execute(source, ["slack", "Slack", '{"account": "team"}'])
        integrations.keep_token(3, "slack", "xoxp-secret")
        app.at(MORNING).do("backup_restore", file=file)
        (todoist,) = app.table("sources")
        assert todoist["kind"] == "todoist" and integrations.token_of(todoist["id"]) == ""
        assert app.table("raw_inputs")[0]["source_id"] == todoist["id"]
        assert integrations.token_of(3) == "xoxp-secret"  # and what's in the file stays

    def test_an_integration_you_had_then_keeps_its_key(
        self, app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(integrations, "secrets_path", lambda: tmp_path / "secrets.toml")
        app.conn.execute("INSERT INTO sources (id, kind, name, config) VALUES (3, 'todoist', 'Todoist', '{}')")
        integrations.keep_token(3, "todoist", "hers")
        file = night(app)
        app.at(MORNING).do("backup_restore", file=file)
        assert [s["id"] for s in app.table("sources")] == [3] and integrations.token_of(3) == "hers"


class TestTheNightAfter:
    def test_the_pass_that_catches_up_leaves_that_nights_backup(self, app: App) -> None:
        """Gone back two nights, the jobs find the nightly pass due and run it: it wrote over the backup of the night
        between, the only one there was of it."""
        older = night(app, "2026-10-19T03:30")
        add(app, "Monday's")
        file = night(app)
        app.at(MORNING).do("backup_restore", file=older)
        settings = {k: v for k, v in app_settings(app).items()}
        nightly(app.conn, app.now_utc, settings, Quiet(), None, folder(app), 1)  # type: ignore[arg-type]
        app.do("backup_restore", file=file)
        assert "Monday's" in titles(app)

    def test_the_next_night_is_backed_up_as_ever(self, app: App) -> None:
        file = night(app)
        app.at(MORNING).do("backup_restore", file=file)
        app.at("2026-10-21T03:30")
        nightly(app.conn, app.now_utc, app_settings(app), Quiet(), None, folder(app), 1)  # type: ignore[arg-type]
        assert (folder(app) / "friday-2026-10-21.db").is_file()

    def test_backups_of_before_a_restore_go_by_age_never_by_how_many(self, app: App) -> None:
        file = night(app)
        app.at(MORNING)
        kept = set()
        for n in range(5):
            add(app, f"Between {n}")
            kept.add(app.do("backup_restore", file=file)["come_back"])
        backup(app.conn, folder(app), 2, date(2026, 10, 21))
        assert len(kept) == 5 and kept <= {p.name for p in folder(app).iterdir()}
        for day in (22, 23, 24):
            backup(app.conn, folder(app), 2, date(2026, 10, day))
        assert [p.name for p in folder(app).glob("before-*")] == []

    def test_the_settings_file_is_read_again(self, app: App) -> None:
        app.conn.execute("INSERT INTO kv (key, value) VALUES ('config_stamp', '\"then\"')")
        file = night(app)
        app.at(MORNING).do("backup_restore", file=file)
        assert "config_stamp" not in [r["key"] for r in app.table("kv")]


class Quiet:
    def publish(self, *said: object) -> None:
        pass


def app_settings(app: App) -> dict[str, Any]:
    from friday.planner.store import load_settings

    return load_settings(app.conn)
