"""Off means off (21 Dec, the user: "when i do show for my 'family' calendars, it didn't show", then chose "Off means
off"): a calendar you hid has a Show button; one you switch off isn't read, so its events are put away and Show had
nothing to bring back. Switching a calendar off takes it off Show (the Mac's title row and the phone's sheet), and
switching it back on brings its Hide back. Black box: Monday 19 Oct 2026, 9am in New York.
"""

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from friday.commands import fetching
from friday.commands.fetching import read_mac
from friday.core.db import MIGRATIONS, connect, rows
from friday.planner.store import load_settings
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app

FAMILY = {"id": "fam", "name": "Family", "account": "iCloud", "type": "caldav", "color": "#3a5a8c", "writable": True}
HOME = {"id": "home", "name": "Home", "account": "iCloud", "type": "caldav", "color": "#5a3a8c", "writable": True}


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def sync(app: App, calendars: list[dict[str, Any]]) -> None:
    at = {"start": "2026-10-20T18:00:00-04:00", "end": "2026-10-20T19:00:00-04:00"}
    events = [
        {"id": f"{c['id']}-dinner@1", "calendar": c["id"], "title": f"{c['name']} dinner"} | at for c in calendars
    ]
    app.do("mac_sync", calendars=calendars, events=events, since="2026-10-18T00:00:00-04:00",
           until="2026-12-01T00:00:00-05:00")  # fmt: skip
    read_mac(app.conn, load_settings(app.conn, 1), app.now_utc, 1)


def hide(app: App, *names: str) -> None:
    look = app.do("settings")["calendar_look"]
    app.do("settings_set", key="calendar_look", value={**look, "toolbar": [*look["toolbar"], *names]})


def toolbar(app: App) -> list[str]:
    return app.do("settings")["calendar_look"]["toolbar"]


def hidden_on_phone(app: App) -> set[str]:
    return {c["name"] for c in app.do("phone_snapshot")["calendars"] if c["hidden"]}


def test_switched_off_a_hidden_calendar_leaves_show_and_comes_back_hidden(app: App) -> None:
    sync(app, [FAMILY, HOME])
    hide(app, "Family")
    assert "Family" in toolbar(app) and "Family" in hidden_on_phone(app)
    app.do("calendar_set", id="fam", mac=True, on=False)
    assert "Family" not in toolbar(app), "off: no Show button that can't show anything"
    assert "Family" not in hidden_on_phone(app), "nor on the phone's Show"
    app.do("calendar_set", id="fam", mac=True, on=True)
    assert "Family" in toolbar(app), "on again: hidden again, as you left it"
    sync(app, [FAMILY, HOME])
    plan = app.do("plan", start="2026-10-20T00:00", end="2026-10-21T00:00", with_hidden=True)
    (dinner,) = [f for f in plan["fixed"] if f["title"] == "Family dinner"]
    assert dinner["hidden_calendar"] == "Family", "its events back, under Show"


def on_phone(app: App) -> set[str]:
    return {c["name"] for c in app.do("phone_snapshot")["calendars"]}


@pytest.mark.parametrize("painted", [False, True])
def test_one_switched_off_leaves_the_phones_show_whether_or_not_it_was_hidden(app: App, painted: bool) -> None:
    """23 Dec, the last audit: one that was showing when it went off stayed in the phone's Show, a switch that showed
    nothing; one you'd given a color did too."""
    sync(app, [FAMILY, HOME])
    look = app.do("settings")["calendar_look"]
    app.do("settings_set", key="calendar_look", value={**look, "colors": {"Family": "pink"} if painted else {}})
    assert on_phone(app) == {"Family", "Home"}
    app.do("calendar_set", id="fam", mac=True, on=False)
    assert on_phone(app) == {"Home"}
    app.do("calendar_set", id="fam", mac=True, on=True)
    assert on_phone(app) == {"Family", "Home"}


def test_one_off_with_a_namesake_still_read_stays_in_the_phones_show(app: App) -> None:
    sync(app, [FAMILY, HOME])
    app.conn.execute(
        "INSERT INTO sources (user_id, kind, name, config, enabled) VALUES (1, 'gcal', 'Family', ?, 1)",
        ['{"calendar": "f@g"}'],
    )
    app.do("calendar_set", id="fam", mac=True, on=False)
    assert "Family" in on_phone(app)


def test_one_off_whose_past_is_still_on_the_phone_can_be_hidden_there(app: App) -> None:
    with_the_past(app)
    assert "Home" in on_phone(app)
    app.do("calendar_set", id="home", mac=True, on=False)
    assert "Home" in on_phone(app), "Monday's dinner is still on the calendar"


def test_one_shown_switched_off_and_on_stays_shown(app: App) -> None:
    sync(app, [FAMILY, HOME])
    app.do("calendar_set", id="home", mac=True, on=False)
    app.do("calendar_set", id="home", mac=True, on=True)
    assert "Home" not in toolbar(app)


def test_a_hidden_calendar_gone_from_the_mac_leaves_show(app: App) -> None:
    sync(app, [FAMILY, HOME])
    hide(app, "Family")
    sync(app, [HOME])  # deleted in Calendar
    app.do("calendar_set", id="fam", mac=True, on=False)  # "No longer on your Mac": stopped
    assert "Family" not in toolbar(app)


def test_other_hidden_calendars_keep_their_buttons(app: App) -> None:
    sync(app, [FAMILY, HOME])
    hide(app, "Family", "Home")
    app.do("calendar_set", id="fam", mac=True, on=False)
    assert toolbar(app) == ["Home"]


@pytest.mark.usefixtures("each_sqlite")
def test_a_friday_already_hidden_and_off_is_put_right(tmp_path: Path) -> None:
    """Migration 053: a calendar hidden and switched off before this (the user's Family calendars, 23 Oct) leaves Show,
    kept as hidden for when it's switched back on; one still read, or hidden with a read namesake, keeps its button."""
    path = tmp_path / "old.db"
    old = sqlite3.connect(path, isolation_level=None)
    for migration in sorted(MIGRATIONS.glob("*.sql")):
        if int(migration.name[:3]) <= 52:
            old.executescript(migration.read_text())
    old.execute("PRAGMA user_version = 52")
    old.executescript(
        """
        INSERT INTO sources (id, kind, name, config, enabled) VALUES
            (1, 'mac', 'Family (iCloud)', '{"calendar": "A", "put_away": {"items": [], "series": []}}', 0),
            (2, 'mac', 'Family (Google)', '{"calendar": "B"}', 0),
            (3, 'mac', 'Library Rooms', '{"calendar": "C"}', 1),
            (4, 'mac', 'Work', '{"calendar": "D"}', 0), (5, 'gcal', 'Work', '{"calendar": "w@x"}', 1),
            (6, 'mac', 'Home', '{"calendar": "E"}', 0);
        INSERT INTO settings (user_id, key, value, version, updated_utc) VALUES (1, 'calendar_look',
            '{"colors": {}, "toolbar": ["Library Rooms", "Family (iCloud)", "Family (Google)", "Work"],
              "show_past_plan": false}', 3, '2026-12-04T20:17Z');
        """
    )
    old.close()
    conn = connect(path)
    (look,) = rows(conn, "SELECT value, version FROM settings WHERE key = 'calendar_look'")
    value = json.loads(look["value"])
    assert value["toolbar"] == ["Library Rooms", "Work"], "the off ones leave; a read one and a read namesake stay"
    assert value["show_past_plan"] is False and look["version"] == 4
    hidden = {r["name"]: json.loads(r["config"]).get("hidden") for r in rows(conn, "SELECT name, config FROM sources")}
    assert hidden == {"Family (iCloud)": True, "Family (Google)": True, "Library Rooms": None, "Work": None,
                      "Home": None}  # fmt: skip
    assert json.loads(rows(conn, "SELECT config FROM sources WHERE id = 1")[0]["config"])["put_away"] == {
        "items": [], "series": []}  # fmt: skip


def test_hidden_with_a_namesake_still_read_keeps_its_button(app: App) -> None:
    """A Google calendar called Family is read too: its Show button still has events to show."""
    sync(app, [FAMILY, HOME])
    app.conn.execute(
        "INSERT INTO sources (user_id, kind, name, config, enabled) VALUES (1, 'gcal', 'Family', ?, 1)",
        ['{"calendar": "f@g"}'],
    )
    hide(app, "Family")
    app.do("calendar_set", id="fam", mac=True, on=False)
    assert "Family" in toolbar(app)


def titles(app: App, day: str, **more: Any) -> dict[str, str | None]:
    plan = app.do("plan", start=f"{day}T00:00", end=f"{day}T23:59", **more)
    return {f["title"]: f.get("hidden_calendar") for f in plan["fixed"]}


def events_in(sent: Any) -> list[dict[str, Any]]:
    """Every event in an answer, wherever it stands in it."""
    if isinstance(sent, list):
        return [e for part in sent for e in events_in(part)]
    if not isinstance(sent, dict):
        return []
    mine = [sent] if "title" in sent and "hidden_calendar" in sent else []
    return mine + [e for part in sent.values() for e in events_in(part)]


def with_the_past(app: App) -> None:
    """Read on Monday the 19th, a dinner that day and one on the 22nd on each calendar; and now it's the 21st."""
    events = [
        {"id": f"{c['id']}-{day}@1", "calendar": c["id"], "title": f"{c['name']} dinner {day}",
         "start": f"2026-10-{day}T18:00:00-04:00", "end": f"2026-10-{day}T19:00:00-04:00"}
        for c in (FAMILY, HOME) for day in (19, 22)
    ]  # fmt: skip
    app.do("mac_sync", calendars=[FAMILY, HOME], events=events, since="2026-10-18T00:00:00-04:00",
           until="2026-12-01T00:00:00-05:00")  # fmt: skip
    read_mac(app.conn, load_settings(app.conn, 1), app.now_utc, 1)
    app.now_utc += 2 * 24 * 60


def test_switching_a_hidden_calendar_off_never_brings_its_past_into_sight(app: App) -> None:
    """22 Dec, the review: it left Show, which was also what hid it, so last week's dinners came onto the calendar."""
    with_the_past(app)
    hide(app, "Family")
    assert set(titles(app, "2026-10-19")) == {"Home dinner 19"}
    app.do("calendar_set", id="fam", mac=True, on=False)
    assert set(titles(app, "2026-10-19")) == {"Home dinner 19"} and set(titles(app, "2026-10-22")) == {"Home dinner 22"}
    assert titles(app, "2026-10-19", with_hidden=True)["Family dinner 19"] == "Family", "the page keeps it out too"
    sent = events_in(app.do("phone_snapshot"))  # the phone keeps out what names a hidden calendar (Snapshot.shown)
    assert [e["hidden_calendar"] for e in sent if e["title"] == "Family dinner 19"] in ([], ["Family"])
    assert any(e["title"] == "Home dinner 19" for e in sent) and "Family" not in hidden_on_phone(app)
    app.do("calendar_set", id="fam", mac=True, on=True)
    assert set(titles(app, "2026-10-19")) == {"Home dinner 19"} and "Family" in toolbar(app)


def test_one_whose_link_or_account_was_removed_while_hidden_stays_hidden(app: App) -> None:
    """Migration 053 took a removed link's name off Show too (22 Dec, the review); its events, never put away, were on
    the calendar at the next start."""
    with_the_past(app)
    app.conn.execute(
        "UPDATE sources SET enabled = 0, config = json_set(config, '$.hidden', json('true')) WHERE name = 'Family'"
    )
    for day in (19, 22):
        assert set(titles(app, f"2026-10-{day}")) == {f"Home dinner {day}"}


@pytest.mark.parametrize("hidden", [True, False])
@pytest.mark.parametrize("renamed", [True, False])
def test_a_google_calendar_back_with_its_account_is_as_you_left_it(app: App, hidden: bool, renamed: bool) -> None:
    """23 Dec, an audit: one hidden, its account removed before migration 053 and then added again, was read again by
    itself and stood on the calendar, no longer hidden and with no Show button."""
    google = FakeGoogle({"fam@group": [event("d", "Dinner", "2026-10-21T18:00", "2026-10-21T19:00")]}, primary="none")
    google.names = {"fam@group": "Family"}

    def read() -> None:
        app.conn.execute("INSERT OR REPLACE INTO kv (user_id, key, value) VALUES (1, 'sync_now', '1')")
        fetching.sync(app.conn, app.now_utc, google=google)

    read()
    app.do("calendar_set", id="fam@group", on=True)
    look = app.do("settings")["calendar_look"]
    app.do("settings_set", key="calendar_look", value={**look, "toolbar": ["Home"], "show_past_plan": False})
    config = {"calendar": "fam@group", "account_removed": True} | ({"hidden": True} if hidden else {})
    app.conn.execute("UPDATE sources SET enabled = 0, config = ? WHERE kind = 'gcal'", [json.dumps(config)])
    if renamed:
        google.names = {"fam@group": "Family (ours)"}
    read()
    name = "Family (ours)" if renamed else "Family"
    assert toolbar(app) == (["Home", name] if hidden else ["Home"])
    assert app.do("settings")["calendar_look"]["show_past_plan"] is False
    (source,) = rows(app.conn, "SELECT enabled, config FROM sources WHERE kind = 'gcal'")
    assert source["enabled"] == 1 and json.loads(source["config"]) == {"calendar": "fam@group"}
    read()
    assert toolbar(app) == (["Home", name] if hidden else ["Home"]), "once"
    app.do("calendar_set", id="fam@group", on=False)
    app.do("calendar_set", id="fam@group", on=True)
    assert (name in toolbar(app)) is hidden


def test_one_shown_when_it_went_off_keeps_its_past_on_the_calendar(app: App) -> None:
    with_the_past(app)
    app.do("calendar_set", id="home", mac=True, on=False)
    assert "Home dinner 19" in titles(app, "2026-10-19") and "Home dinner 22" not in titles(app, "2026-10-22")


def test_another_of_its_name_read_since_shows(app: App) -> None:
    """Family switched off, hidden, then a Google calendar called Family added: that one was never hidden."""
    with_the_past(app)
    hide(app, "Family")
    app.do("calendar_set", id="fam", mac=True, on=False)
    app.conn.execute("UPDATE sources SET kind = 'gcal', name = 'Family' WHERE name = 'Home'")
    assert "Home dinner 19" in titles(app, "2026-10-19")
