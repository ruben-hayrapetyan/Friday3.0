"""Phones (commands/phones.py) at the edges: a code needs this Mac on Tailscale, two
phones of one name are told apart, a phone that isn't paired can't be removed, and a pairing that fails partway
leaves nothing changed. Tailscale is a stand-in."""

import re
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
import segno

from friday.commands import phones
from friday.commands.registry import run
from friday.core.db import connect
from friday.core.items import FieldError
from friday.planner.store import kv_set
from friday.sync import tailnet
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> App:
    monkeypatch.setattr(tailnet, "address", lambda *_: "100.64.0.1")
    monkeypatch.setattr(tailnet, "name", lambda *_: "mac.example.ts.net")
    app = new_app(tmp_path)
    app.do("phone_set", on=True)
    return app


def code(app: App) -> str:
    return app.do("phone_pair")["url"].split("#", 1)[1]


def test_a_code_needs_this_mac_on_tailscale(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tailnet, "address", lambda *_: None)
    monkeypatch.setattr(tailnet, "name", lambda *_: None)
    with pytest.raises(FieldError, match="isn't on Tailscale right now"):
        app.do("phone_pair")


def test_two_phones_of_one_name_are_told_apart(app: App) -> None:
    assert phones.pair(app.conn, 1, code(app), "iPhone", app.now_utc)
    assert phones.pair(app.conn, 1, code(app), "iPhone", app.now_utc)
    assert sorted(p["name"] for p in app.do("phone_status")["phones"]) == ["iPhone", "iPhone 2"]


def test_a_phone_that_isnt_paired_cant_be_removed(app: App) -> None:
    with pytest.raises(FieldError, match="That phone isn't paired any more"):
        app.do("phone_forget", id="nope")


def test_a_pairing_that_fails_partway_changes_nothing(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    given = code(app)
    before = app.table("kv")

    def broken(conn: sqlite3.Connection, user_id: int, key: str, value: dict) -> None:
        conn.execute("DELETE FROM kv WHERE key = 'phone_codes'")
        raise RuntimeError("disk full")

    monkeypatch.setattr(phones, "store", broken)
    with pytest.raises(RuntimeError, match="disk full"):
        phones.pair(app.conn, 1, given, "iPhone", app.now_utc)
    assert app.table("kv") == before  # the code is still there to use


def test_pairing_inside_a_transaction_already_open_uses_that_one(app: App) -> None:
    given = code(app)
    app.conn.execute("BEGIN")
    assert phones.pair(app.conn, 1, given, "iPad", app.now_utc)
    app.conn.execute("ROLLBACK")  # the transaction it was part of decides: taken back, it never paired
    assert app.do("phone_status")["phones"] == []


# QR codes as the page draws them: segno's SVG with a viewBox and no size of its own, so the page's box shows all of it


def drawn(svg: str) -> tuple[int, set[tuple[int, int]]]:
    """A segno SVG read back: its viewBox's side in modules, and the dark modules its path draws (column, row)."""
    view = re.search(r'viewBox="0 0 (\d+) (\d+)"', svg)
    assert view and view[1] == view[2], f"no square viewBox: {svg[:80]}"
    scale = int(re.search(r"scale\((\d+)\)", svg)[1])  # type: ignore[index]
    path = re.search(r'class="qrline"[^>]* d="([^"]+)"', svg)[1]  # type: ignore[index]
    x = y = 0.0
    dark: set[tuple[int, int]] = set()
    for op, args in re.findall(r"([Mmh])([-\d.\s]+)", path):
        n = [float(a) for a in args.split()]
        if op == "M":
            x, y = n
        elif op == "m":
            x, y = x + n[0], y + n[1]
        else:
            dark |= {(int(x) + i, int(y)) for i in range(int(n[0]))}
            x += n[0]
    return int(view[1]) // scale, dark


def encodes(svg: str, text: str) -> bool:
    """Whether the SVG draws the QR code of `text` whole: every module of it, its quiet border inside the viewBox."""
    code = segno.make(text, error="m")
    border = 2
    side, dark = drawn(svg)
    want = {(c + border, r + border) for r, row in enumerate(code.matrix) for c, v in enumerate(row) if v}
    return side == len(code.matrix) + 2 * border and dark == want


def test_a_qr_code_is_drawn_whole_at_the_size_the_page_gives_it() -> None:
    """14 Dec: with segno's own width and height (222px for a pairing link), the page's 180px box showed its top-left
    corner, two of its three corner squares cut: no camera could read it. A viewBox, no size: the page sizes it."""
    for text in ("http://mac.tail0000.ts.net:8765/pair#" + "A" * 24, "https://apps.apple.com/app/id6745123456"):
        svg = phones.qr_svg(text)
        tag = svg[: svg.index(">")]
        assert "width=" not in tag and "height=" not in tag, tag
        assert encodes(svg, text)
    assert not encodes(phones.qr_svg("https://apps.apple.com/app/id1"), "https://apps.apple.com/app/id2")


def test_the_pairing_code_is_its_links_qr_code(app: App) -> None:
    made = app.do("phone_pair")
    assert encodes(made["svg"], made["url"])


# Friday for iPhone, offered in Settings → Phone (14 Dec, the user: "release the app to only test users first", "i
# just care if the app is not advertised to non-test users"): a test user's Friday on a Mac says where to get it, with
# a QR code, until a phone of theirs has linked. Everyone's does since 25 Dec ("both regular and test get the linux and
# the phone now"); held back again (IPHONE_APP_FOR_EVERYONE), nobody else's would.


def offered(app: App, user_id: int = 1) -> dict | None:
    return run(app.conn, "phone_status", {}, now_utc=app.now_utc, user_id=user_id).result["iphone_app"]


def joined(app: App, known: bool | None, user_id: int = 1) -> None:
    kv_set(app.conn, "update_test_user", {"key": "k-1", "name": "Alex", "known": known}, user_id)


@pytest.fixture
def mac(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(phones, "on_a_mac", lambda: True)


def test_the_iphone_app_is_offered_to_a_test_user_on_a_mac_until_their_phone_links(app: App, mac: None) -> None:
    joined(app, known=True)
    found = offered(app)
    assert found is not None
    assert found["url"] == phones.iphone_app_url() == f"https://apps.apple.com/app/id{phones.IPHONE_APP_ID}"
    assert encodes(found["svg"], found["url"])  # the phone's camera opens the App Store page
    app.do("phone_link_report", state="linked")  # a phone of theirs linked: how it's going, not where to get it
    assert offered(app) is None and app.do("phone_status")["iphone"]["state"] == "linked"


NOT_TEST_USERS = ["nobody joined", "a code not checked yet", "a code the site doesn't know", "a device removed"]


@pytest.mark.parametrize("who", NOT_TEST_USERS)
def test_the_iphone_app_is_offered_to_everyone_and_held_back_only_to_test_users(
    app: App, mac: None, monkeypatch: pytest.MonkeyPatch, who: str
) -> None:
    if who == "a code not checked yet":
        kv_set(app.conn, "update_test_user", {"code": "K7QF-29XM", "name": None, "known": None}, 1)
    elif who == "a code the site doesn't know":
        kv_set(app.conn, "update_test_user", {"code": "K7QF-29XM", "name": None, "known": False}, 1)
    elif who == "a device removed":  # removed in the hub, the public feed says nobody: known False, key kept
        joined(app, known=False)
    assert offered(app) is not None
    monkeypatch.setattr(phones, "IPHONE_APP_FOR_EVERYONE", False)
    assert offered(app) is None


def test_the_iphone_app_isnt_offered_where_friday_isnt_on_a_mac(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """It links to Friday on a Mac: a Linux test user's Friday never sends them to it."""
    monkeypatch.setattr(phones, "on_a_mac", lambda: False)
    joined(app, known=True)
    assert offered(app) is None
    monkeypatch.setattr(phones, "IPHONE_APP_FOR_EVERYONE", True)
    assert offered(app) is None


def test_held_back_each_user_is_offered_it_as_their_own_friday_says(
    app: App, mac: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(phones, "IPHONE_APP_FOR_EVERYONE", False)
    joined(app, known=True, user_id=1)
    assert offered(app, 1) is not None and offered(app, 2) is None


def test_offered_to_everyone_once_it_is_not_once_a_phone_links(
    app: App, mac: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(phones, "IPHONE_APP_FOR_EVERYONE", True)
    assert offered(app) is not None
    app.do("phone_link_report", state="linked")
    assert offered(app) is None


def test_who_its_offered_to() -> None:
    """Glass box: on a Mac, not linked, and for everyone or a test user."""
    for mac in (True, False):
        for test_user in (True, False):
            for linked in (True, False):
                for everyone in (True, False):
                    got = phones.offers_iphone_app(mac=mac, test_user=test_user, linked=linked, for_everyone=everyone)
                    assert got == (mac and not linked and (everyone or test_user))


def test_the_iphone_app_as_shipped_for_everyone_with_its_apple_id() -> None:
    """Its Apple ID (App Store Connect → App Information) is all digits: a placeholder would send people to a page that
    isn't there. Offered to test users only until 25 Dec, the user: "both regular and test get the linux and the phone
    now"."""
    assert re.fullmatch(r"[0-9]+", phones.IPHONE_APP_ID), phones.IPHONE_APP_ID
    assert phones.IPHONE_APP_FOR_EVERYONE is True


# 23 Dec, the audit: one report of "iCloud isn't ready" took the offer away for good, with no phone ever linked


@pytest.mark.parametrize("state", ["unlinked", "failed"])
def test_a_link_that_never_was_doesnt_end_the_offer(app: App, mac: None, state: str) -> None:
    joined(app, known=True)
    app.do("phone_link_report", state=state, said="iCloud isn't ready on this Mac.")
    assert offered(app) is not None
    app.at("2026-10-20T09:00")  # the Mac app has said nothing since: there's no phone to say anything about
    assert offered(app) is not None and app.do("phone_status")["iphone"]["state"] == "stopped"
    app.do("phone_link_report", state="linked")
    assert offered(app) is None
    app.do("phone_link_report", state=state, said="iCloud isn't ready on this Mac.")  # linked before: how it's going
    assert offered(app) is None


# 23 Dec, the audit: every request of a paired phone's, reads too, waited for whatever Friday was saving, and failed
# after 5 seconds of it; the same question asked on the computer was answered at once


def sessions(app: App) -> str:
    return phones.pair(app.conn, 1, code(app), "iPhone", app.now_utc) or ""


def held_by_another(app: App) -> sqlite3.Connection:
    path = app.conn.execute("PRAGMA database_list").fetchone()["file"]
    other = connect(path)
    other.execute("BEGIN IMMEDIATE")
    return other


def test_a_phone_is_let_in_while_friday_is_saving(app: App) -> None:
    session = sessions(app)
    assert phones.known(app.conn, 1, session, app.now_utc)  # noted this minute
    writing = held_by_another(app)
    patience = app.conn.execute("PRAGMA busy_timeout").fetchone()[0]
    began = time.monotonic()
    assert phones.known(app.conn, 1, session, app.now_utc)
    assert not phones.known(app.conn, 1, "ph_guess", app.now_utc)
    assert phones.known(app.conn, 1, session, app.now_utc + 1)  # a minute later: let in, the note left for the next
    assert time.monotonic() - began < 2
    assert app.do("phone_status")["phones"][0]["last_used"] == "2026-10-19T09:00"
    writing.execute("ROLLBACK")
    assert phones.known(app.conn, 1, session, app.now_utc + 1)
    assert app.do("phone_status")["phones"][0]["last_used"] == "2026-10-19T09:01"
    assert app.conn.execute("PRAGMA busy_timeout").fetchone()[0] == patience  # the connection as it was


def test_a_phone_removed_as_it_asks_is_not_written_back(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """8 Nov: read before it was removed, noted after, it was paired again."""
    session = sessions(app)
    (phone,) = app.do("phone_status")["phones"]
    real = phones.alone

    @contextmanager
    def removed_meanwhile(conn: sqlite3.Connection) -> Iterator[None]:
        app.do("phone_forget", id=phone["id"])
        with real(conn):
            yield

    monkeypatch.setattr(phones, "alone", removed_meanwhile)
    assert not phones.known(app.conn, 1, session, app.now_utc + 1)
    monkeypatch.undo()
    assert app.do("phone_status")["phones"] == [] and not phones.known(app.conn, 1, session, app.now_utc + 1)
