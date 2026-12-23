"""Mail read without Google's sign-in never asks for Google (23 Dec, the audit: a Gmail by app password, iCloud or
Outlook switched on the one mail setting every mailbox shares, and the Plan page then said in red "Google isn't
connected: press Connect…", for good, though the mail was read fine; removing the mailbox didn't clear it)."""

from pathlib import Path

import pytest

from friday.commands import gmail_app, mail_app
from friday.integrations import outlook
from friday.planner.store import kv_get, kv_set, load_settings
from friday.server import jobs
from friday.server.events import Hub
from friday.sync import google_auth
from tests.commands.helpers import App, new_app

PASSWORD = "abcdefghijklmnop"


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> App:
    monkeypatch.setattr(gmail_app.imap_mail, "check", lambda *args: None)  # the mail servers are never reached
    monkeypatch.setattr(mail_app.imap_any, "check", lambda *args: None)
    monkeypatch.setattr(jobs, "sync", lambda *args, **kwargs: 0)
    return new_app(tmp_path)


def connect(app: App, kind: str) -> str:
    if kind == "gmail":
        app.do("gmail_app_set", address="me@gmail.com", password=PASSWORD)
        return "me@gmail.com"
    if kind == "icloud":
        app.do("mail_app_set", provider="icloud", address="me@icloud.com", password=PASSWORD)
        return "me@icloud.com"
    outlook.keep("me@outlook.com", "tokens")  # as its sign-in keeps it (commands/integrations.signed_in)
    app.do("settings_set", key="gmail", value=load_settings(app.conn)["gmail"].model_dump() | {"enabled": True})
    return "me@outlook.com"


def remove(app: App, kind: str, address: str) -> None:
    if kind == "gmail":
        app.do("gmail_app_set", address=address, password="")
    else:
        app.do("mail_app_forget", address=address)


def banner(app: App, tmp_path: Path) -> str | None:
    jobs.sync_sources(app.conn, app.now_utc, load_settings(app.conn), Hub(), None, tmp_path / "backups", 1)
    return kv_get(app.conn, "server_problems", {}, 1).get("google")


def google_account(tmp_path: Path, *scopes: str) -> None:
    google_auth.rewrite(tmp_path, lambda found, have: {"me@cornell.edu": {"scopes": list(scopes)}})


@pytest.mark.parametrize("kind", ["gmail", "icloud", "outlook"])
def test_a_mailbox_of_its_own_needs_nothing_of_google(app: App, tmp_path: Path, kind: str) -> None:
    address = connect(app, kind)
    assert load_settings(app.conn)["gmail"].enabled and banner(app, tmp_path) is None
    google_account(tmp_path, *google_auth.CALENDAR_SCOPES)  # Google for its calendars alone: nor "Gmail isn't allowed"
    assert banner(app, tmp_path) is None
    remove(app, kind, address)
    assert banner(app, tmp_path) is None and not load_settings(app.conn)["gmail"].enabled


def test_a_calendar_waiting_on_google_is_still_said_beside_a_mailbox_of_its_own(app: App, tmp_path: Path) -> None:
    connect(app, "icloud")
    app.do("settings_set", key="gcal", value={"read": ["primary"]})
    assert (banner(app, tmp_path) or "").startswith("Google isn't connected")


def test_mail_stays_on_while_any_mailbox_is_left(app: App, tmp_path: Path) -> None:
    connected = {kind: connect(app, kind) for kind in ("gmail", "icloud", "outlook")}
    for kind in ("gmail", "icloud"):
        remove(app, kind, connected[kind])
        assert load_settings(app.conn)["gmail"].enabled  # the ones left are read by the same setting
    remove(app, "outlook", connected["outlook"])
    assert not load_settings(app.conn)["gmail"].enabled


def test_mail_stays_on_for_a_google_account_that_reads_it(app: App, tmp_path: Path) -> None:
    google_account(tmp_path, *google_auth.CALENDAR_SCOPES, google_auth.GMAIL_SCOPE)
    remove(app, "gmail", connect(app, "gmail"))
    assert load_settings(app.conn)["gmail"].enabled and banner(app, tmp_path) is None


def test_a_mail_setting_friday_toml_sets_is_left_to_it(app: App) -> None:
    address = connect(app, "gmail")
    kv_set(app.conn, "config_keys", ["gmail"])
    remove(app, "gmail", address)
    assert load_settings(app.conn)["gmail"].enabled


def test_gmail_switched_on_with_no_mailbox_still_waits_on_google(app: App, tmp_path: Path) -> None:
    app.do("settings_set", key="gmail", value={"enabled": True})
    assert (banner(app, tmp_path) or "").startswith("Google isn't connected")
    google_account(tmp_path, *google_auth.CALENDAR_SCOPES)
    assert (banner(app, tmp_path) or "").startswith("Gmail isn't allowed yet")
