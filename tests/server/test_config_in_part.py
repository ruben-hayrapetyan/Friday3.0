"""`friday.toml` changes what it names and nothing else, and is read again whatever became of the last reading (24 Dec,
the second audit: a file with only `day_start` in its [time] table took the timezone away, so the app stayed on
"Friday is getting ready…", and mending or deleting the file wasn't noticed; one key that couldn't be saved left the
keys after it undone, with nothing said)."""

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from friday.commands.registry import run as run_command
from friday.core.db import connect
from friday.core.items import FieldError
from friday.core.settings import DEFAULTS, export_toml
from friday.planner.store import kv_get, load_settings
from friday.server import config
from friday.server import main as fridayd
from friday.server.config import apply_config
from friday.server.jobs import run_due
from tests.commands.helpers import SLEEP, TZ, App, new_app
from tests.server.test_jobs import in_the_app, zone
from tests.server.test_jobs_problems import Recorder

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=3)


@pytest.fixture
def file(no_personal_config: Path) -> Path:
    return no_personal_config / "friday.toml"


saves = iter(range(1, 10**6))


def save(file: Path, text: str | bytes) -> None:
    """Saved in an editor: at a time of its own, however fast the test is."""
    file.write_bytes(text if isinstance(text, bytes) else text.encode())
    at = 1_800_000_000 + next(saves)
    os.utime(file, (at, at))


def minute(app: App, tmp_path: Path, hub: Recorder | None = None) -> list[str]:
    """The next minute's pass of the job loop."""
    app.now_utc += 1
    return run_due(app.conn, app.now_utc, hub or Recorder(), None, tmp_path / "backups")  # type: ignore[arg-type]


def trouble(app: App) -> str | None:
    return kv_get(app.conn, "server_problems", {}).get("config")


def owned(app: App) -> list[str]:
    return kv_get(app.conn, "config_keys", [])


def raw(app: App, key: str) -> Any:
    return app.do("settings")[key]


# What it names


def test_a_time_table_without_the_timezone_keeps_it(app: App, tmp_path: Path, file: Path) -> None:
    save(file, '[time]\nday_start = "05:00"\n')
    minute(app, tmp_path)
    now = load_settings(app.conn)["time"]
    assert (now.timezone, now.day_start, now.horizon_days) == (TZ, "05:00", 3)
    status = app.do("status")
    assert status["ready"] is True and status["problems"] == [] and status["config_keys"] == ["time"]
    save(file, '[time]\nweek_start = "sun"\n')  # the next save too, whichever field
    minute(app, tmp_path)
    now = load_settings(app.conn)["time"]
    assert (now.timezone, now.day_start, now.week_start) == (TZ, "05:00", "sun")


IN_PART = [
    # what you had, what the file says, and what there is then: the AI you chose, the switch, the port your app is on…
    ("llm", {"provider": "openai", "daily_calls": 7}, "[llm]\ndaily_tokens = 9\n",
     {"provider": "openai", "model": "gpt-5", "daily_calls": 7, "daily_tokens": 9}),
    ("gcal", {"read": ["primary"], "publish": True}, '[gcal]\nread = ["Classes"]\n',
     {"read": ["Classes"], "publish": True}),
    ("gmail", {"enabled": True, "max_per_sync": 5}, "[gmail]\nmax_per_sync = 9\n", {"enabled": True}),
    ("server", {"port": 8123}, '[server]\nlog_level = "debug"\n', {"port": 8123, "log_level": "debug"}),
    ("notify", {"morning_brief": False}, '[notify]\napp_url = "https://x.example"\n', {"morning_brief": False}),
    ("jobs", {"backup_keep": 3}, "[jobs]\ntick_replan_min = 5\n", {"backup_keep": 3, "tick_replan_min": 5}),
    ("pace", {"default": "Easy"}, '[pace.weekly]\nsat = "Push"\n', {"default": "Easy", "weekly": {"sat": "Push"}}),
    ("breaks", {"plan_meals": True, "pause": {"calendars": ["Work"], "tags": ["Lab"]}},
     '[breaks.pause]\ntags = ["Gym"]\n',
     {"plan_meals": True, "pause": {"repeating": "all", "calendars": ["Work"], "tags": ["Gym"], "series_kept": [],
                                    "series_paused": []}}),
    ("event_kinds", {"class": {"before_min": 20, "after_min": 5}}, "[event_kinds.class]\nafter_min = 15\n",
     {"class": {"before_min": 20, "after_min": 15}, "exam": {"before_min": 15, "after_min": 0}}),
]  # fmt: skip


@pytest.mark.parametrize(("key", "had", "said", "then"), IN_PART, ids=[case[0] for case in IN_PART])
def test_any_table_changes_only_what_it_names(
    app: App, tmp_path: Path, file: Path, key: str, had: dict, said: str, then: dict
) -> None:
    app.do("settings_set", key=key, value=had)
    save(file, said)
    minute(app, tmp_path)
    now = raw(app, key)
    assert {k: now[k] for k in then} == then and trouble(app) is None and owned(app) == [key]


def test_one_night_one_pace_and_one_kind_leave_the_others(app: App, tmp_path: Path, file: Path) -> None:
    """A table of named things: the ones it names. One pace alone took the default pace away, which every day's
    planning reads."""
    kinds = raw(app, "presets")
    save(file, '[sleep.mon]\nwake = "06:00"\n[paces.Crunch]\ncapacity = 1.3\n[presets.Reading]\nimportance = 4\n')
    minute(app, tmp_path)
    assert trouble(app) is None
    assert raw(app, "sleep") == SLEEP | {"mon": SLEEP["mon"] | {"wake": "06:00"}}
    assert set(raw(app, "paces")) == {*DEFAULTS["paces"], "Crunch"}
    assert raw(app, "presets") == kinds | {"Reading": kinds["Reading"] | {"importance": 4}}


def test_another_ai_brings_its_own_models_and_address(app: App, tmp_path: Path, file: Path) -> None:
    app.do("settings_set", key="llm", value={"provider": "compatible", "model": "m", "base_url": "http://x.example/v1"})
    save(file, '[llm]\nprovider = "openai"\n')
    minute(app, tmp_path)
    now = raw(app, "llm")
    assert (now["provider"], now["model"], now["base_url"]) == ("openai", "gpt-5", None)


def test_an_empty_table_changes_nothing(app: App, tmp_path: Path, file: Path) -> None:
    before = app.do("settings")
    save(file, "[time]\n[gcal]\n[server]\n[sleep]\n")
    minute(app, tmp_path)
    assert app.do("settings") == before and app.do("status")["ready"] is True and trouble(app) is None


def test_half_a_table_that_cant_stand_alone_is_said_and_takes_nothing(app: App, tmp_path: Path, file: Path) -> None:
    save(file, '[time]\nday_start = "05:00"\n[pace]\ndefault = "Sprint"\n')  # no pace is called that
    minute(app, tmp_path)
    assert "Sprint, isn't one of your saved paces" in (trouble(app) or "")
    assert load_settings(app.conn)["time"].day_start == "04:00" and owned(app) == []
    save(file, '[pace]\ndefault = "Sprint"\n[paces.Sprint]\ncapacity = 1.4\n')  # in the same file, in either order
    minute(app, tmp_path)
    assert trouble(app) is None and raw(app, "pace")["default"] == "Sprint"


def test_you_and_an_assistant_change_only_what_you_name_too(app: App) -> None:
    for actor in ("cli", "mcp:claude", "you"):
        app.actor = actor
        app.do("settings_set", key="time", value={"day_start": "05:00"})
        assert app.do("status")["ready"] is True and load_settings(app.conn)["time"].timezone == TZ
    with pytest.raises(FieldError, match="timezone"):  # nor is it taken away by name
        app.do("settings_set", key="time", value={"timezone": None})
    assert load_settings(app.conn)["time"].timezone == TZ


# Mended or deleted


def unset(app: App, file: Path) -> None:
    """A Friday as the last version left it: the timezone gone, the file read."""
    save(file, '[time]\nday_start = "05:00"\n')
    app.conn.execute("""UPDATE settings SET value = '{"timezone": null, "day_start": "05:00"}' WHERE key = 'time'""")
    for key, value in (("config_keys", ["time"]), ("config_stamp", file.stat().st_mtime_ns)):
        app.conn.execute("INSERT INTO kv (user_id, key, value) VALUES (1, ?, ?)", [key, json.dumps(value)])


def test_a_friday_with_no_timezone_reads_the_mended_file(app: App, tmp_path: Path, file: Path) -> None:
    unset(app, file)
    assert minute(app, tmp_path) == ["config"] and app.do("status")["ready"] is False  # the file alone, till it's set
    save(file, '[time]\ntimezone = "America/Chicago"\nday_start = "05:00"\n')
    ran = minute(app, tmp_path)
    assert app.do("status")["ready"] is True and zone(app) == "America/Chicago"
    assert "sync" in ran and "nightly" in ran  # and everything else goes on in the same minute


def test_deleting_the_file_is_noticed_with_no_timezone_too(app: App, tmp_path: Path, file: Path) -> None:
    unset(app, file)
    file.unlink()
    minute(app, tmp_path)
    assert owned(app) == []
    fridayd.initialize(tmp_path / "friday.db", TZ, "23:30", "07:30", 60)
    assert app.do("status")["ready"] is True


def test_the_next_start_sets_the_timezone_the_file_doesnt_name(app: App, tmp_path: Path, file: Path) -> None:
    """The Mac app runs `fridayd init` when Friday isn't set up. It was refused, and would have put 11:30pm to 7:30am
    over your nights."""
    unset(app, file)
    fridayd.initialize(tmp_path / "friday.db", TZ, "22:00", "06:00", 60)
    now = load_settings(app.conn)
    assert (now["time"].timezone, now["time"].day_start) == (TZ, "05:00")
    assert raw(app, "sleep") == SLEEP


def test_a_file_mended_after_it_couldnt_be_used_is(app: App, tmp_path: Path, file: Path) -> None:
    for wrong in ("[time\n", '[time]\nday_start = "5"\n', "[tme]\n", b"\xff\n"):
        save(file, wrong)
        minute(app, tmp_path)
        assert trouble(app) and str(file) in trouble(app) and load_settings(app.conn)["time"].day_start == "04:00"
        save(file, '[time]\nhorizon_days = 3\nday_start = "04:00"\n')
        minute(app, tmp_path)
        assert trouble(app) is None


# The first start


@pytest.fixture
def new(tmp_path: Path) -> App:
    return App(connect(tmp_path / "friday.db"), 29_867_820)


def test_a_first_start_with_a_time_table_is_set_up(new: App, tmp_path: Path, file: Path) -> None:
    save(file, '[time]\nday_start = "05:00"\n[engine]\nseed = 3\n')
    assert minute(new, tmp_path) == ["config"] and owned(new) == ["engine", "time"]
    fridayd.initialize(tmp_path / "friday.db", TZ, "23:30", "07:30", 60)
    now = load_settings(new.conn)
    assert (now["time"].timezone, now["time"].day_start, now["engine"].seed) == (TZ, "05:00", 3)
    assert now["sleep"]["sun"].bedtime == "23:30" and new.do("status")["ready"] is True
    assert len(minute(new, tmp_path)) > 10 and zone(new) == TZ


def test_a_first_start_with_everything_in_the_file_needs_no_setup(new: App, tmp_path: Path, file: Path) -> None:
    nights = "".join(f'[sleep.{d}]\nbedtime = "22:00"\nwake = "06:00"\nmargin_min = 30\n' for d in WEEKDAYS)
    save(file, '[time]\ntimezone = "Europe/Vienna"\n' + nights)
    assert len(minute(new, tmp_path)) > 10 and new.do("status")["ready"] is True
    fridayd.initialize(tmp_path / "friday.db", TZ, "23:30", "07:30", 60)  # what the file says stays
    assert zone(new) == "Europe/Vienna" and raw(new, "sleep")["mon"]["bedtime"] == "22:00"


def test_one_night_named_before_there_are_any_is_used_once_there_are(new: App, tmp_path: Path, file: Path) -> None:
    save(file, '[sleep.fri]\nbedtime = "01:00"\n')
    minute(new, tmp_path)
    assert "sleep" in (trouble(new) or "")
    fridayd.initialize(tmp_path / "friday.db", TZ, "23:30", "07:30", 60)
    minute(new, tmp_path)
    assert trouble(new) is None and raw(new, "sleep")["fri"]["bedtime"] == "01:00"
    assert raw(new, "sleep")["thu"]["bedtime"] == "23:30"


def test_every_key_can_be_in_the_file_before_friday_is_set_up(new: App, tmp_path: Path, file: Path) -> None:
    save(file, export_toml(DEFAULTS))
    minute(new, tmp_path)
    assert trouble(new) is None and set(owned(new)) == {k for k, v in DEFAULTS.items() if v is not None}


def test_init_says_what_it_did(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    fridayd.initialize(tmp_path / "friday.db", TZ, "22:15", "06:45", 60)
    assert "Friday is set up in" in (said := capsys.readouterr().out) and f"({TZ}, sleep 22:15–06:45)" in said
    fridayd.initialize(tmp_path / "friday.db", "Asia/Tokyo", "23:30", "07:30", 60)
    said = capsys.readouterr().out
    assert "was set up already" in said and f"({TZ}, sleep 22:15–06:45)" in said and "Settings" in said


# Your Mac's timezone


def test_the_macs_zone_is_followed_unless_the_file_names_one(
    app: App, tmp_path: Path, file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save(file, '[time]\nday_start = "05:00"\n')
    in_the_app(monkeypatch, TZ)
    minute(app, tmp_path)
    in_the_app(monkeypatch, "America/Chicago")  # landed in Chicago
    minute(app, tmp_path)
    assert zone(app) == "America/Chicago" and load_settings(app.conn)["time"].day_start == "05:00"
    with pytest.raises(FieldError, match="set in friday.toml"):  # the rest of the table is the file's
        app.do("settings_set", key="time", value={"day_start": "06:00"})
    save(file, '[time]\ntimezone = "Europe/Vienna"\n')
    minute(app, tmp_path)
    in_the_app(monkeypatch, "America/New_York")
    minute(app, tmp_path)
    assert zone(app) == "Europe/Vienna"


# All of it or none of it


def test_a_pattern_that_cant_be_read_is_said_and_nothing_applies(app: App, tmp_path: Path, file: Path) -> None:
    save(file, 'clock = "24h"\n[[categories.categories]]\nname = "Gym"\ncolor = "green"\npattern = "gym("\n'
               "[planner]\ndebounce_s = 7\n")  # fmt: skip
    minute(app, tmp_path)
    assert "categories: the pattern of Gym can't be read" in (said := trouble(app) or "") and "value:" not in said
    now = load_settings(app.conn)
    assert (now["clock"], now["planner"].debounce_s, owned(app)) == ("12h", 3, [])
    assert next(r for r in app.table("job_runs") if r["name"] == "config")["last_status"] == "ok"
    app.do("settings_set", key="clock", value="24h")  # nothing is locked in the app by a file that isn't used
    save(file, "[planner]\ndebounce_s = 7\n")
    minute(app, tmp_path)
    assert trouble(app) is None and load_settings(app.conn)["planner"].debounce_s == 7


def failing_at(monkeypatch: pytest.MonkeyPatch, key: str, error: Exception) -> None:
    def run(conn: Any, name: str, payload: dict[str, Any], **kwargs: Any) -> Any:
        if payload.get("key") == key:
            raise error
        return run_command(conn, name, payload, **kwargs)

    monkeypatch.setattr(config, "run", run)


def test_a_busy_database_is_tried_again_the_next_minute(
    app: App, tmp_path: Path, file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save(file, 'clock = "24h"\n[planner]\ndebounce_s = 7\n[jobs]\nbackup_keep = 3\n')
    failing_at(monkeypatch, "planner", sqlite3.OperationalError("database is locked"))
    minute(app, tmp_path)
    monkeypatch.setattr(config, "run", run_command)
    minute(app, tmp_path)
    now = load_settings(app.conn)
    assert (now["clock"], now["planner"].debounce_s, now["jobs"].backup_keep) == ("24h", 7, 3)
    assert owned(app) == ["clock", "jobs", "planner"]
    written = [json.loads(r["input"])["key"] for r in app.table("command_log") if r["actor"] == "config"]
    assert sorted(written) == ["clock", "jobs", "planner"], "what was saved before isn't saved again"


def test_a_key_refused_as_its_saved_is_said_once(
    app: App, tmp_path: Path, file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save(file, "[planner]\ndebounce_s = 7\n")
    failing_at(monkeypatch, "planner", FieldError("value", "planner: not now"))
    minute(app, tmp_path)
    assert "planner: not now" in (trouble(app) or "") and owned(app) == []
    asked: list[str] = []
    monkeypatch.setattr(config, "run", lambda conn, name, payload, **kwargs: asked.append(payload["key"]))
    minute(app, tmp_path)
    assert asked == [], "the same file isn't tried every minute"


def test_a_file_that_cant_be_opened_is_said_and_read_once_it_can(
    app: App, tmp_path: Path, file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save(file, "[planner]\ndebounce_s = 7\n")
    real = Path.read_text

    def refused(path: Path, *args: Any, **kwargs: Any) -> str:
        if path == file:
            raise PermissionError(13, "Permission denied")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", refused)
    minute(app, tmp_path)
    assert "Permission denied" in (trouble(app) or "")
    monkeypatch.setattr(Path, "read_text", real)  # allowed again: the file itself is as it was
    minute(app, tmp_path)
    assert trouble(app) is None and load_settings(app.conn)["planner"].debounce_s == 7


def test_a_second_reading_of_the_same_file_writes_nothing(app: App, file: Path) -> None:
    save(file, '[time]\nday_start = "05:00"\n[sleep.mon]\nwake = "06:00"\n')
    assert apply_config(app.conn, app.now_utc, file) == ["time", "sleep"]
    save(file, '[time]\nday_start = "05:00"\n[sleep.mon]\nwake = "06:00"\n')  # saved again as it is
    assert apply_config(app.conn, app.now_utc, file) == []
