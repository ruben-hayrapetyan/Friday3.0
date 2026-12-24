"""Mail read without Google's sign-in never asks for Google (23 Dec, the audit: a Gmail by app password, iCloud or
Outlook switched on the one mail setting every mailbox shares, and the Plan page then said in red "Google isn't
connected: press Connect…", for good, though the mail was read fine; removing the mailbox didn't clear it). Since 24 Dec
they leave that switch, "Read my Gmail", alone: it's Google's connection's, and connecting iCloud had Friday read a
Gmail you had switched off. Friday until then had switched it on, so removing the last mailbox still switches it off."""

from pathlib import Path

import pytest

from friday.commands import gmail_app, mail_app
from friday.commands.fetching import FAILURES_FOR_BANNER, failing_sources, sync
from friday.integrations import keys, oauth, outlook
from friday.planner.store import kv_get, kv_set, load_settings
from friday.server import jobs
from friday.server.events import Hub
from friday.sim.fakes import FakeGmail, mail
from friday.sync import google_auth
from tests.commands.helpers import App, new_app
from tests.ingest.fakes import FakeClient
from tests.integrations.fake_microsoft import FakeGraph
from tests.integrations.test_outlook import sign_in

PASSWORD = "abcdefghijklmnop"
GRAPH: list[FakeGraph] = []  # Microsoft's stand-in, for the test running
ME = "me@cornell.edu"
KINDS = ["gmail", "icloud", "outlook"]


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> App:
    monkeypatch.setattr(gmail_app.imap_mail, "check", lambda *args: None)  # the mail servers are never reached
    monkeypatch.setattr(mail_app.imap_any, "check", lambda *args: None)
    monkeypatch.setattr(jobs, "sync", lambda *args, **kwargs: 0)
    monkeypatch.setattr(keys, "PLACES", [])  # never your real keys file
    monkeypatch.setenv("FRIDAY_MICROSOFT_CLIENT_ID", "00000000-f00d-4000-8000-000000000001")
    keys.kept.cache_clear()
    GRAPH[:] = [FakeGraph("")]
    monkeypatch.setitem(oauth.TRANSPORTS, "outlook_mail", GRAPH[0].transport)
    monkeypatch.setattr(outlook, "TRANSPORT", [GRAPH[0].transport])
    return new_app(tmp_path)


def connect(app: App, kind: str) -> str:
    if kind == "gmail":
        app.do("gmail_app_set", address="me@gmail.com", password=PASSWORD)
        return "me@gmail.com"
    if kind == "icloud":
        app.do("mail_app_set", provider="icloud", address="me@icloud.com", password=PASSWORD)
        return "me@icloud.com"
    assert sign_in(app, GRAPH[0])[0]
    return "maria@outlook.com"


def remove(app: App, kind: str, address: str) -> None:
    if kind == "gmail":
        app.do("gmail_app_set", address=address, password="")
    else:
        app.do("mail_app_forget", address=address)


def banner(app: App, tmp_path: Path) -> str | None:
    jobs.sync_sources(app.conn, app.now_utc, load_settings(app.conn), Hub(), None, tmp_path / "backups", 1)
    return kv_get(app.conn, "server_problems", {}, 1).get("google")


def google_account(tmp_path: Path, *scopes: str) -> None:
    google_auth.rewrite(tmp_path, lambda found, have: {ME: {"scopes": list(scopes)}})


def switch(app: App, on: bool) -> None:
    """Read my Gmail, in Settings."""
    app.do("settings_set", key="gmail", value=load_settings(app.conn)["gmail"].model_dump() | {"enabled": on})


@pytest.mark.parametrize("on", [False, True])
@pytest.mark.parametrize("kind", KINDS)
def test_connecting_a_mailbox_of_its_own_leaves_read_my_gmail_as_you_set_it(
    app: App, tmp_path: Path, kind: str, on: bool
) -> None:
    """24 Dec, the audit: switched off with a Google account that allows its mail, it was on again without a word once
    iCloud, Outlook or an app password's Gmail was connected, and that account's mail went to the AI."""
    google_account(tmp_path, *google_auth.CALENDAR_SCOPES, google_auth.GMAIL_SCOPE)
    switch(app, on)
    connect(app, kind)
    assert load_settings(app.conn)["gmail"].enabled is on
    school = {ME: FakeGmail([mail("a1", "Prof <prof@cs.cornell.edu>", "Homework 2 deadline", "<p>Due Monday.</p>")])}
    sync(app.conn, app.now_utc, client=FakeClient({"is_syllabus": False, "items": []}), mail=school)
    assert [r["title"] for r in app.table("raw_inputs")] == (["Homework 2 deadline"] if on else [])


@pytest.mark.parametrize("kind", KINDS)
def test_a_mailbox_of_its_own_needs_nothing_of_google(app: App, tmp_path: Path, kind: str) -> None:
    switch(app, True)  # as connecting one did until 24 Dec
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
    switch(app, True)
    connected = {kind: connect(app, kind) for kind in KINDS}
    for kind in ("gmail", "icloud"):
        remove(app, kind, connected[kind])
        assert load_settings(app.conn)["gmail"].enabled  # the ones left are read by the same setting
    remove(app, "outlook", connected["outlook"])
    assert not load_settings(app.conn)["gmail"].enabled


def test_mail_stays_on_for_a_google_account_that_reads_it(app: App, tmp_path: Path) -> None:
    google_account(tmp_path, *google_auth.CALENDAR_SCOPES, google_auth.GMAIL_SCOPE)
    switch(app, True)
    remove(app, "gmail", connect(app, "gmail"))
    assert load_settings(app.conn)["gmail"].enabled and banner(app, tmp_path) is None


def test_a_mail_setting_friday_toml_sets_is_left_to_it(app: App) -> None:
    switch(app, True)
    address = connect(app, "gmail")
    kv_set(app.conn, "config_keys", ["gmail"])
    remove(app, "gmail", address)
    assert load_settings(app.conn)["gmail"].enabled


def test_gmail_switched_on_with_no_mailbox_still_waits_on_google(app: App, tmp_path: Path) -> None:
    app.do("settings_set", key="gmail", value={"enabled": True})
    assert (banner(app, tmp_path) or "").startswith("Google isn't connected")
    google_account(tmp_path, *google_auth.CALENDAR_SCOPES)
    assert (banner(app, tmp_path) or "").startswith("Gmail isn't allowed yet")


def test_the_google_account_removed_nothing_is_asked_of_google(app: App, tmp_path: Path) -> None:
    """24 Dec, the audit: "Google isn't connected: press Connect…" stayed on the Plan page for an account removed on
    purpose, until "Read my Gmail" was found and switched off. The switch is left on: Google asks about mail while it
    is, so the account connected again is read as before."""
    google_account(tmp_path, *google_auth.CALENDAR_SCOPES, google_auth.GMAIL_SCOPE)
    switch(app, True)
    sync(app.conn, app.now_utc, client=FakeClient({"is_syllabus": False, "items": []}), mail={ME: FakeGmail([])})
    assert banner(app, tmp_path) is None
    app.do("google_remove", account=ME)
    assert banner(app, tmp_path) is None and load_settings(app.conn)["gmail"].enabled
    google_account(tmp_path, *google_auth.CALENDAR_SCOPES)  # connected again, its mail not allowed: that's said
    assert (banner(app, tmp_path) or "").startswith("Gmail isn't allowed yet")


def test_one_of_two_google_accounts_removed_the_other_is_still_asked_for(app: App, tmp_path: Path) -> None:
    """Its sign-in lost some other way, a mailbox still to be read is worth a word."""
    switch(app, True)
    google_account(tmp_path, *google_auth.CALENDAR_SCOPES, google_auth.GMAIL_SCOPE)
    boxes = {ME: FakeGmail([]), "two@gmail.com": FakeGmail([])}
    sync(app.conn, app.now_utc, client=FakeClient({"is_syllabus": False, "items": []}), mail=boxes)
    app.do("google_remove", account=ME)
    assert (banner(app, tmp_path) or "").startswith("Google isn't connected")


GONE = "RefreshError: ('invalid_grant: Token has been expired or revoked.', {'error': 'invalid_grant'})"


def gmail_failing(app: App, account: str) -> None:
    app.conn.execute(
        "INSERT INTO sources (user_id, kind, name, config, last_error, failures) VALUES (1, 'gmail', 'Gmail', ?, ?, ?)",
        [f'{{"account": "{account}"}}', GONE, FAILURES_FOR_BANNER],
    )


def test_with_read_my_gmail_off_its_trouble_isnt_said_any_more(app: App) -> None:
    """24 Dec, the audit: switched off because it couldn't be read, the banner went on saying it can't for good."""
    switch(app, True)
    gmail_failing(app, ME)
    assert [s[:20] for s in failing_sources(app.conn, 1)] == ["Gmail can't be read:"]
    switch(app, False)
    assert failing_sources(app.conn, 1) == []
    switch(app, True)
    assert len(failing_sources(app.conn, 1)) == 1


def test_a_gmail_by_app_password_that_fails_is_said_whatever_the_switch(app: App) -> None:
    connect(app, "gmail")
    gmail_failing(app, "me@gmail.com")
    switch(app, False)
    assert len(failing_sources(app.conn, 1)) == 1
