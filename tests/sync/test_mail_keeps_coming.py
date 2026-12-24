"""Mail keeps being read (23 Dec, the audit). A mailbox removed and connected again is read again; a message gone
from the mailbox stops only itself; more new messages than one reading takes are read in the next ones; an earlier
message is read when the thread's newest isn't; a mail server that goes quiet, or isn't one, is said to be so; one
message with a broken header, or two files of one name, lose nothing else. Black box through the commands and the
sync, against the stand-in mail servers; glass box on the readers."""

import imaplib
import json
from datetime import date
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import pytest

from friday.commands import fetching
from friday.commands.fetching import sync
from friday.commands.mail import OLDER, WITH_PDFS
from friday.core.items import FieldError
from friday.ingest import llm
from friday.integrations import oauth, outlook
from friday.integrations.base import ConnectorError
from friday.sim.fakes import FakeGmail, mail
from friday.sync import gmail, google_auth, imap_any, imap_mail
from tests.commands.helpers import App, new_app
from tests.ingest.fakes import FakeClient
from tests.integrations.fake_microsoft import TOKENS, FakeGraph
from tests.integrations.test_outlook import sign_in
from tests.sync.test_imap_any import FakeMailServer
from tests.sync.test_imap_any import message as plain_message
from tests.sync.test_imap_mail import FakeImap
from tests.sync.test_imap_mail import message as gmail_message

NOTHING = {"is_syllabus": False, "items": []}
ICLOUD = "maria@icloud.com"
APP_PASSWORD = "abcd-efgh-ijkl-mnop"
GMAIL = "student@gmail.com"
GMAIL_PASSWORD = "abcdefghijklmnop"
PROF = "Prof <prof@cs.cornell.edu>"


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)
    app.do("settings_set", key="gmail", value={"enabled": True, "sender_domains": ["cornell.edu"]})
    return app


def reading(app: App, later: int = 0, client: Any = None) -> None:
    sync(app.conn, app.now_utc + later, client=client or FakeClient(NOTHING))


def rows_of(app: App) -> dict[str, tuple[str, str | None]]:
    return {r["title"]: (r["status"], r["error"]) for r in app.table("raw_inputs")}


def add(server: FakeMailServer, subject: str, body: str = "Due Friday.", mid: str | None = None, **more: Any) -> None:
    server.mails[len(server.mails) + 1] = plain_message(PROF, subject, body, mid or f"{subject}@cornell.edu", **more)


@pytest.fixture
def icloud(app: App, monkeypatch: pytest.MonkeyPatch) -> FakeMailServer:
    server = FakeMailServer([])
    monkeypatch.setattr(imap_mail, "CONNECT", [server])
    app.do("mail_app_set", provider="icloud", address=ICLOUD, password=APP_PASSWORD)
    return server


class TestConnectedAgain:
    """Removed, then connected again, a mailbox said it was read and never was: its source stayed switched off."""

    def test_a_mailbox_by_app_password_is_read_again(self, app: App, icloud: FakeMailServer) -> None:
        add(icloud, "Lab 1")
        reading(app)
        app.do("mail_app_forget", address=ICLOUD)
        add(icloud, "Lab 2")
        app.do("mail_app_set", provider="icloud", address=ICLOUD, password=APP_PASSWORD)
        reading(app, 1)
        assert rows_of(app)["Lab 2"][0] == "extracted"
        (source,) = [s for s in app.table("sources") if s["kind"] == "mail"]
        assert (source["enabled"], source["failures"], source["last_error"]) == (1, 0, None)

    def test_a_gmail_by_app_password_is_read_again(self, app: App, monkeypatch: pytest.MonkeyPatch) -> None:
        server = FakeImap([(1, 501, gmail_message(PROF, "Lab 1", "Due Friday."))])
        monkeypatch.setattr(imap_mail, "CONNECT", [server])
        app.do("gmail_app_set", address=GMAIL, password=GMAIL_PASSWORD)
        reading(app)
        app.do("gmail_app_set", address=GMAIL, password="")
        server.mails[2] = (2007, 502, gmail_message(PROF, "Lab 2", "Due Monday."))
        app.do("gmail_app_set", address=GMAIL, password=GMAIL_PASSWORD)
        reading(app, 1)
        assert rows_of(app)["Lab 2"][0] == "extracted"

    def test_an_outlook_mailbox_signed_in_again_is_read_again(self, app: App, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("FRIDAY_MICROSOFT_CLIENT_ID", "00000000-f00d-4000-8000-000000000001")
        graph = FakeGraph("")
        monkeypatch.setitem(oauth.TRANSPORTS, "outlook_mail", graph.transport)
        monkeypatch.setattr(outlook, "TRANSPORT", [graph.transport])
        graph.mail("prof@cs.cornell.edu", "Lab 1", "Due Friday.", conversation="one")
        sign_in(app, graph)
        reading(app)
        app.do("mail_app_forget", address="maria@outlook.com")
        graph.mail("prof@cs.cornell.edu", "Lab 2", "Due Monday.", "2026-10-19T12:00:00Z", conversation="two")
        assert sign_in(app, graph)[0]
        reading(app, 1)
        assert rows_of(app)["Lab 2"][0] == "extracted"

    def test_an_address_read_another_way_comes_back_with_it(self, app: App, monkeypatch: pytest.MonkeyPatch) -> None:
        """Its app password removed, the same Gmail allowed through Google's sign-in is read again. (The last mailbox
        gone switches "Read my Gmail" off, and Google is asked for mail only once you switch it on.)"""
        monkeypatch.setattr(imap_mail, "CONNECT", [FakeImap([])])
        app.do("gmail_app_set", address=GMAIL, password=GMAIL_PASSWORD)
        reading(app)
        app.do("gmail_app_set", address=GMAIL, password="")
        app.do("settings_set", key="gmail", value={"enabled": True})
        box = FakeGmail([mail("a1", PROF, "Lab 2", "<p>Due Monday.</p>")])
        sync(app.conn, app.now_utc + 60, client=FakeClient(NOTHING), mail={GMAIL: box})
        assert rows_of(app)["Lab 2"][0] == "extracted"

    def test_one_that_stopped_answering_starts_afresh(self, app: App, icloud: FakeMailServer) -> None:
        """A new password pasted over the old one: the failures and the reason go at once, not at the next reading."""
        reading(app)
        icloud.password = "changed-on-you"
        reading(app, 60)
        icloud.password = "new-password-now"
        app.do("mail_app_set", provider="icloud", address=ICLOUD, password="new-password-now")
        (source,) = [s for s in app.table("sources") if s["kind"] == "mail"]
        assert (source["last_error"], source["failures"], source["last_sync_utc"]) == (None, 0, None)


class TestGoneFromTheMailbox:
    """ "Read it" on a message since moved or deleted stopped the whole mailbox from ever being read."""

    def skipped(self, app: App, icloud: FakeMailServer) -> int:
        icloud.mails[1] = plain_message("Ana <ana@gmail.com>", "Lunch", "Lunch today?", "lunch@gmail.com")
        reading(app)
        (row,) = [r for r in app.table("raw_inputs") if r["title"] == "Lunch"]
        assert row["status"] == "ignored"
        app.do("mail_retry", id=row["id"])
        return row["id"]

    def test_only_that_message_is_failed_and_the_mail_goes_on(self, app: App, icloud: FakeMailServer) -> None:
        self.skipped(app, icloud)
        icloud.mails = {2: plain_message(PROF, "HW9", "Due Friday.", "hw9@cornell.edu")}
        reading(app, 1)
        got = rows_of(app)
        assert got["Lunch"] == ("failed", "That message is no longer in your mailbox")
        assert got["HW9"][0] == "extracted"
        (source,) = [s for s in app.table("sources") if s["kind"] == "mail"]
        assert source["last_error"] is None and source["failures"] == 0

    @pytest.mark.parametrize("status", [404, 410])
    def test_a_message_gmail_or_outlook_says_is_gone(self, app: App, status: int) -> None:
        class Gone(Exception):
            status_code = status

        class Emptied(FakeGmail):
            def get(self, userId: str, id: str, format: str) -> Any:  # noqa: A002, N803
                if id == "a1" and self.fetched:
                    raise Gone("Requested entity was not found.")
                return super().get(userId, id, format)

        box = Emptied([mail("a1", "Ana <ana@gmail.com>", "Lunch", "<p>Lunch today?</p>")])
        sync(app.conn, app.now_utc, client=FakeClient(NOTHING), mail={GMAIL: box})
        app.do("mail_retry", id=app.table("raw_inputs")[0]["id"])
        box.messages_by_id["a2"] = mail("a2", PROF, "HW9", "<p>Due Friday.</p>")
        sync(app.conn, app.now_utc + 1, client=FakeClient(NOTHING), mail={GMAIL: box})
        assert rows_of(app) == {"Lunch": ("failed", "That message is no longer in your mailbox"),
                                "HW9": ("extracted", None)}  # fmt: skip

    def test_a_message_microsoft_no_longer_has(self) -> None:
        graph = FakeGraph("")
        reader = outlook.GraphMailService(TOKENS, {}, graph.transport, today=date(2026, 10, 20))
        with pytest.raises(LookupError, match="no longer has that message"):
            reader.read("AAkALg0404")

    def test_the_mailbox_being_down_still_waits(self, app: App, icloud: FakeMailServer) -> None:
        """Only a message that's gone is given up: with the mail server down, it waits for the next reading."""
        self.skipped(app, icloud)

        def down(host: str) -> Any:
            raise OSError("no route to host")

        imap_mail.CONNECT[0] = down
        reading(app, 1)
        assert rows_of(app)["Lunch"] == ("ignored", WITH_PDFS)
        (source,) = [s for s in app.table("sources") if s["kind"] == "mail"]
        assert source["failures"] == 1


class TestMoreThanOneReadingTakes:
    """With more new messages than one reading takes, the older ones were never read and nothing said so."""

    def test_the_rest_are_read_in_the_next_readings_newest_first(self, app: App, icloud: FakeMailServer) -> None:
        app.do("settings_set", key="gmail",
               value={"enabled": True, "sender_domains": ["cornell.edu"], "max_per_sync": 3})  # fmt: skip
        for n in range(1, 8):
            add(icloud, f"HW{n}")
        reading(app)
        assert set(rows_of(app)) == {"HW7", "HW6", "HW5"}
        reading(app, 30)
        assert set(rows_of(app)) == {f"HW{n}" for n in range(2, 8)}
        add(icloud, "HW8")
        reading(app, 60)
        assert set(rows_of(app)) == {f"HW{n}" for n in range(1, 9)}
        assert {status for status, _ in rows_of(app).values()} == {"extracted"}

    def test_an_earlier_message_of_a_thread_read_last_time_isnt_read_twice(
        self, app: App, icloud: FakeMailServer
    ) -> None:
        """The thread's newest is judged from the whole list, though it was read a reading before."""
        app.do("settings_set", key="gmail",
               value={"enabled": True, "sender_domains": ["cornell.edu"], "max_per_sync": 1})  # fmt: skip
        add(icloud, "HW1", mid="hw1@cornell.edu")
        add(icloud, "Re: HW1", mid="re-hw1@cornell.edu", refs="<hw1@cornell.edu>")
        reading(app)
        reading(app, 30)
        assert rows_of(app) == {"Re: HW1": ("extracted", None), "HW1": ("ignored", OLDER)}

    def test_gmail_lists_page_after_page(self) -> None:
        box = FakeGmail([mail(f"m{n}", PROF, f"HW{n}", "x") for n in range(7)])
        box.page = 3
        assert [m for m, _ in gmail.message_ids(box, "newer_than:14d", 100)] == [f"m{n}" for n in range(7)]
        assert [m for m, _ in gmail.message_ids(box, "newer_than:14d", 5)] == [f"m{n}" for n in range(5)]

    def test_outlook_lists_page_after_page(self) -> None:
        graph = FakeGraph("")
        for n in range(1, 8):
            graph.mail("prof@cs.cornell.edu", f"HW{n}", "x", f"2026-10-19T0{n}:00:00Z", conversation=str(n))
        graph.mail_page = 3
        reader = outlook.GraphMailService(TOKENS, {}, graph.transport, today=date(2026, 10, 20))
        assert len(reader.message_ids("newer_than:2d", 100)) == 7
        assert len(reader.message_ids("newer_than:2d", 5)) == 5


class TestTheThreadsNewestIsSkipped:
    """ "PS5 is due Friday", then "Thanks!" with nothing quoted: neither was read, and the first said it had been."""

    def test_the_earlier_message_is_read_on_its_own(self, app: App, icloud: FakeMailServer) -> None:
        app.do("settings_set", key="gmail", value={"enabled": True})
        icloud.mails = {
            1: plain_message("Lee <lee@gmail.com>", "PS5", "PS5 is due Friday at 5pm", "ps5@gmail.com"),
            2: plain_message("Ana <ana@gmail.com>", "Re: PS5", "Thanks!", "re@gmail.com", "<ps5@gmail.com>"),
        }
        icloud.mails[2] = icloud.mails[2].replace(b"Subject: Re: PS5", b"Subject: Re: that")
        reading(app)
        got = rows_of(app)
        assert got["PS5"] == ("extracted", None)
        assert got["Re: that"][0] == "ignored" and got["Re: that"][1] != OLDER


class TestHowOften:
    def test_other_mail_alone_is_read_every_half_hour_not_every_minute(
        self, app: App, icloud: FakeMailServer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[str] = []

        def dial(host: str) -> Any:
            asked.append(host)
            return icloud

        monkeypatch.setattr(imap_mail, "CONNECT", [dial])
        for minute in range(10):
            reading(app, minute)
        assert len(asked) == 1
        reading(app, 31)
        assert len(asked) == 2

    def test_a_gmail_that_isnt_read_any_more_doesnt_make_the_others_due(
        self, app: App, icloud: FakeMailServer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Its last reading stays as old as it is, with "Read my Gmail" off or its account let in for calendars only."""
        asked: list[str] = []
        monkeypatch.setattr(imap_mail, "CONNECT", [lambda host: asked.append(host) or icloud])
        config = json.dumps({"account": GMAIL})
        app.conn.execute("INSERT INTO sources (user_id, kind, name, config, last_sync_utc) "
                         "VALUES (1, 'gmail', 'Gmail', ?, '2026-10-01T12:00Z')", [config])  # fmt: skip
        for minute in range(10):
            reading(app, minute)
        assert len(asked) == 1

    def test_a_mailbox_just_connected_is_read_at_once_beside_one_read_a_minute_ago(
        self, app: App, icloud: FakeMailServer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reading(app)
        server = FakeImap([(1, 501, gmail_message(PROF, "Lab 1", "Due Friday."))])
        monkeypatch.setattr(imap_mail, "CONNECT", [lambda host: server if host == "imap.gmail.com" else icloud])
        app.do("gmail_app_set", address=GMAIL, password=GMAIL_PASSWORD)
        reading(app, 1)
        assert "Lab 1" in rows_of(app)


class TestTheSwitchOfGmailThroughGoogle:
    """ "Read my Gmail" (in Google Calendar's box) stopped every mailbox, while the others still said Reading."""

    def test_off_it_stops_google_s_own_reading_and_leaves_the_other_mailboxes(
        self, app: App, icloud: FakeMailServer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        app.do("settings_set", key="gmail", value={"enabled": False, "sender_domains": ["cornell.edu"]})
        add(icloud, "Lab 1")
        monkeypatch.setattr(
            fetching.google_auth, "per_account",
            lambda given, folder, make, scopes=(): (
                {GMAIL: lambda: pytest.fail("Gmail was read while switched off")} if scopes else {}
            ),
        )  # fmt: skip
        reading(app)
        assert rows_of(app)["Lab 1"][0] == "extracted"


class TestAMailServerThatGoesQuiet:
    """Friday's jobs share one thread: a mail server that never answered stopped them all until a restart."""

    def test_the_connection_gives_up_after_a_while(self, monkeypatch: pytest.MonkeyPatch) -> None:
        made: dict[str, Any] = {}

        def dial(host: str = "", port: int = 993, **more: Any) -> Any:
            made.update(more, host=host)
            raise TimeoutError("timed out")

        monkeypatch.setattr(imaplib, "IMAP4_SSL", dial)
        monkeypatch.delenv("FRIDAY_IMAP")  # nothing is dialed: which server it would be
        with pytest.raises(OSError, match="timed out"):
            imap_mail.check(GMAIL, GMAIL_PASSWORD)
        assert made["host"] == "imap.gmail.com" and 5 <= made["timeout"] <= 60
        made.clear()
        with pytest.raises(OSError, match="timed out"):
            imap_any.check("other", "me@uni.edu", "pw", "imap.uni.edu")
        assert made["host"] == "imap.uni.edu" and 5 <= made["timeout"] <= 60

    @pytest.mark.parametrize("wrong", [imaplib.IMAP4.abort("socket error: EOF"), imaplib.IMAP4.error("not IMAP")])
    def test_a_server_that_hangs_up_at_once_is_said_to_be_no_mail_server(
        self, app: App, monkeypatch: pytest.MonkeyPatch, wrong: Exception
    ) -> None:
        def dial(host: str) -> Any:
            raise wrong

        monkeypatch.setattr(imap_mail, "CONNECT", [dial])
        with pytest.raises(FieldError, match="didn't answer as a mail server"):
            app.do("mail_app_set", provider="other", address="me@uni.edu", password="pw", host="www.uni.edu")
        with pytest.raises(FieldError, match="didn't answer as a mail server"):
            app.do("gmail_app_set", address=GMAIL, password=GMAIL_PASSWORD)

    def test_a_password_with_an_accent_is_said_to_be_wrong(self, app: App, icloud: FakeMailServer) -> None:
        for password in ("pässword1", "••••••••"):
            with pytest.raises(FieldError, match="letters? .*app password") as said:
                app.do("mail_app_set", provider="icloud", address=ICLOUD, password=password)
            assert said.value.field == "password"
        with pytest.raises(FieldError, match="16 letters"):
            app.do("gmail_app_set", address=GMAIL, password="äbcdefghijklmnop")


BROKEN = b"From: a <b@[x>\r\nTo: maria@icloud.com\r\nSubject: You won\r\nDate: Mon, 19 Oct 2026 10:00:00 -0400\r\n"


class TestOneBrokenMessage:
    """A message with a broken address, spam mostly, ended the reading each time: older mail was never read."""

    @pytest.mark.parametrize("sender", [b"a <b@[x>", b'"'])
    def test_a_broken_sender_stops_nothing(self, app: App, icloud: FakeMailServer, sender: bytes) -> None:
        add(icloud, "HW1")
        raw = BROKEN.replace(b"a <b@[x>", sender) + b"Message-ID: <won@x.com>\r\n\r\nClick here\r\n"
        icloud.mails[2] = raw.replace(b"\r\n", b"\n")
        reading(app)
        got = rows_of(app)
        assert got["HW1"][0] == "extracted" and got["You won"][0] == "ignored"
        assert [s["last_error"] for s in app.table("sources") if s["kind"] == "mail"] == [None]

    def test_a_broken_message_id_stops_nothing(self, app: App, icloud: FakeMailServer) -> None:
        add(icloud, "HW1")
        icloud.mails[2] = (BROKEN + b"Message-ID: <a@[>\r\n\r\nClick here\r\n").replace(b"\r\n", b"\n")
        reading(app)
        assert rows_of(app)["HW1"][0] == "extracted" and "You won" in rows_of(app)

    def test_one_friday_cant_read_at_all_is_failed_and_the_rest_go_on(
        self, app: App, icloud: FakeMailServer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        add(icloud, "HW1")
        add(icloud, "Odd")
        read = imap_mail.ImapService.read

        def odd(self: Any, message_id: str) -> Any:
            if message_id.startswith("Odd"):
                raise AttributeError("'InvalidHeaderDefect' object has no attribute 'all_defects'")
            return read(self, message_id)

        monkeypatch.setattr(imap_mail.ImapService, "read", odd)
        reading(app)
        by_id = {r["external_id"]: (r["status"], r["error"]) for r in app.table("raw_inputs")}
        assert by_id["HW1@cornell.edu"][0] == "extracted"
        assert by_id["Odd@cornell.edu"][0] == "failed" and "couldn't read this message" in by_id["Odd@cornell.edu"][1]
        reading(app, 60)
        assert [s["last_error"] for s in app.table("sources") if s["kind"] == "mail"] == [None]

    def test_the_mailbox_failing_halfway_is_the_mailboxs_failure(
        self, app: App, icloud: FakeMailServer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The connection lost is no message's fault: nothing is marked, and the next reading has them all."""
        add(icloud, "HW1")
        read = imap_mail.ImapService.read

        def lost(self: Any, message_id: str) -> Any:
            raise imaplib.IMAP4.abort("socket error: EOF")

        monkeypatch.setattr(imap_mail.ImapService, "read", lost)
        reading(app)
        assert rows_of(app) == {}
        monkeypatch.setattr(imap_mail.ImapService, "read", read)
        reading(app, 60)
        assert rows_of(app)["HW1"][0] == "extracted"


def with_files(*files: tuple[str, str, bytes]) -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = PROF, ICLOUD, "Syllabus"
    m["Date"], m["Message-ID"] = "Mon, 19 Oct 2026 10:00:00 -0400", "<syllabus@cornell.edu>"
    m.set_content("Attached.")
    for name, kind, content in files:
        main, sub = kind.split("/")
        m.add_attachment(content, maintype=main, subtype=sub, filename=name)
    return m.as_bytes()


class TestEveryPdfOfAMessage:
    def test_two_of_one_name_and_one_sent_as_a_plain_file_are_all_read(self, app: App, icloud: FakeMailServer) -> None:
        icloud.mails[1] = with_files(
            ("document.pdf", "application/pdf", b"%PDF-1"), ("document.pdf", "application/pdf", b"%PDF-2"),
            ("CS 1110.pdf", "application/octet-stream", b"%PDF-3"), ("notes.docx", "application/octet-stream", b"PK"),
        )  # fmt: skip
        reading(app)
        files = {r["external_id"]: r["title"] for r in app.table("raw_inputs") if r["media_type"] == "application/pdf"}
        assert sorted(files.values()) == ["CS 1110.pdf", "document.pdf", "document.pdf"]
        assert "syllabus@cornell.edu#document.pdf" in files  # the first keeps the id it always had

    def test_one_too_big_is_said_to_be_left_out(
        self, app: App, icloud: FakeMailServer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(imap_mail, "MAX_PDF_BYTES", 10)
        icloud.mails[1] = with_files(("Syllabus.pdf", "application/pdf", b"%PDF-1.4 and a lot more"),
                                     ("Map.pdf", "application/pdf", b"%PDF-1"))  # fmt: skip
        reading(app)
        (row,) = [m for m in app.do("mail_log") if m["subject"] == "Syllabus"]
        assert row["status"] == "read" and row["why"] == "Left out: Syllabus.pdf is over 5 MB"

    def test_gmail_and_outlook_take_and_leave_the_same(self) -> None:
        big = gmail.MAX_PDF_BYTES + 1

        def part(name: str, kind: str, size: int) -> dict[str, Any]:
            return {"mimeType": kind, "filename": name, "body": {"attachmentId": name, "size": size}}

        parts = [part("a.pdf", "application/octet-stream", 9), part("b.docx", "application/octet-stream", 9),
                 part("c.pdf", "application/pdf", big)]  # fmt: skip
        payload = {"headers": [{"name": "Subject", "value": "Files"}], "parts": parts}
        message = {"id": "a1", "threadId": "t", "payload": payload}
        got = gmail.read(FakeGmail([message]), "a1")
        assert [p.name for p in got.pdfs] == ["a.pdf"] and got.left_out == ["c.pdf"]
        graph = FakeGraph("")
        sent = graph.mail("prof@cs.cornell.edu", "Files", "Attached.", pdf=True)
        graph.attached[sent] = [
            {"id": "1", "name": "a.pdf", "contentType": "application/octet-stream", "size": 9},
            {"id": "2", "name": "b.docx", "contentType": "application/octet-stream", "size": 9},
            {"id": "3", "name": "c.pdf", "contentType": "application/pdf", "size": big},
        ]
        got = outlook.GraphMailService(TOKENS, {}, graph.transport).read(sent)
        assert [p.name for p in got.pdfs] == ["a.pdf"] and got.left_out == ["c.pdf"]


FOUND = {"is_syllabus": False, "items": [{"title": "Lab report", "preset": "Assignment", "confidence": 0.9}]}


class SignedOut:
    """The AI's command, signed out: it answers nothing, and what it's asked waits."""

    def __init__(self) -> None:
        self.messages = self

    def create(self, **request: Any) -> Any:
        raise llm.CommandFailed("claude exited 1: Not logged in")


def asked_about(app: App) -> list[str]:
    return [s["input"]["title"] for s in app.do("inbox")["suggestions"]]


class TestRemovedWhileItsMailWaited:
    """24 Dec, the audit: mail piles up unread while the AI is signed out or none is chosen; the mailbox removed
    meanwhile, all of it still went to the AI once it answered, and its tasks came to the Inbox."""

    def test_a_mailbox_by_app_password(self, app: App, icloud: FakeMailServer) -> None:
        add(icloud, "Lab 1")
        reading(app, client=SignedOut())
        app.do("mail_app_forget", address=ICLOUD)
        ai = FakeClient(FOUND)
        reading(app, 120, ai)
        assert ai.calls == [] and asked_about(app) == []
        (seen,) = app.do("mail_log")
        assert seen["status"] == "skipped" and "removed" in seen["why"]
        app.do("mail_app_set", provider="icloud", address=ICLOUD, password=APP_PASSWORD)  # back: read after all
        reading(app, 121, ai)
        assert len(ai.calls) == 1 and asked_about(app) == ["Lab report"]

    def test_a_gmail_by_app_password(self, app: App, monkeypatch: pytest.MonkeyPatch) -> None:
        server = FakeImap([(1, 501, gmail_message(PROF, "Lab 1", "Due Friday."))])
        monkeypatch.setattr(imap_mail, "CONNECT", [lambda host: server])
        app.do("gmail_app_set", address=GMAIL, password=GMAIL_PASSWORD)
        reading(app, client=SignedOut())
        assert [r["status"] for r in app.table("raw_inputs")] == ["new"]
        app.do("gmail_app_set", address=GMAIL, password="")
        ai = FakeClient(FOUND)
        reading(app, 120, ai)
        assert ai.calls == [] and asked_about(app) == []
        app.do("gmail_app_set", address=GMAIL, password=GMAIL_PASSWORD)
        reading(app, 121, ai)
        assert asked_about(app) == ["Lab report"]

    def test_a_google_account(self, app: App, tmp_path: Path) -> None:
        def signed_in() -> None:
            scopes = [*google_auth.LOGIN_SCOPES, google_auth.GMAIL_SCOPE]
            google_auth.rewrite(tmp_path, lambda found, have: {GMAIL: {"token": "x", "scopes": scopes}})

        signed_in()
        box = {GMAIL: FakeGmail([mail("a1", PROF, "Lab 1", "<p>Due Friday.</p>")])}
        sync(app.conn, app.now_utc, client=SignedOut(), mail=box)
        assert [r["status"] for r in app.table("raw_inputs")] == ["new"]
        app.do("google_remove", account=GMAIL)
        ai = FakeClient(FOUND)
        reading(app, 120, ai)
        assert ai.calls == [] and asked_about(app) == []
        signed_in()
        sync(app.conn, app.now_utc + 121, client=ai, mail=box)
        assert len(ai.calls) == 1 and asked_about(app) == ["Lab report"]

    def test_another_mailboxs_mail_is_still_read(
        self, app: App, icloud: FakeMailServer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        server = FakeImap([(1, 501, gmail_message(PROF, "Lab 2", "Due Friday."))])
        monkeypatch.setattr(imap_mail, "CONNECT", [lambda host: server if host == "imap.gmail.com" else icloud])
        app.do("gmail_app_set", address=GMAIL, password=GMAIL_PASSWORD)
        add(icloud, "Lab 1")
        reading(app, client=SignedOut())
        app.do("mail_app_forget", address=ICLOUD)
        reading(app, 120)
        assert rows_of(app)["Lab 1"][0] == "ignored" and rows_of(app)["Lab 2"][0] == "extracted"

    @pytest.mark.parametrize("when", [1, 2])  # while its first message is with the AI, or its second
    def test_removed_while_its_mail_is_being_read_the_rest_isnt(
        self, app: App, icloud: FakeMailServer, when: int
    ) -> None:
        for n in (1, 2, 3):
            add(icloud, f"Lab {n}")

        class Reading(FakeClient):
            def create(self, **request: Any) -> Any:
                answer = super().create(**request)
                if len(self.calls) == when:
                    app.do("mail_app_forget", address=ICLOUD)
                return answer

        ai = Reading(FOUND)
        reading(app, client=ai)
        assert len(ai.calls) == when and len(asked_about(app)) == when - 1  # the answer that came after, too late


class TestWhyMailWaits:
    """24 Dec, the audit: with the AI signed out, a mailbox said why its mail waits for ten minutes of each hour, and
    looked fine for the rest: each good reading of the mailbox took the reason away."""

    def why(self, app: App) -> str | None:
        (source,) = [s for s in app.table("sources") if s["kind"] == "mail"]
        return source["last_error"]

    def test_the_mailbox_says_so_until_the_ai_answers(self, app: App, icloud: FakeMailServer) -> None:
        add(icloud, "Lab 1")
        for minute in range(150):
            reading(app, minute, SignedOut())
            assert "isn't signed in" in (self.why(app) or ""), minute
        reading(app, 24 * 60)
        assert rows_of(app)["Lab 1"][0] == "extracted" and self.why(app) is None
        reading(app, 24 * 60 + 1)
        assert self.why(app) is None

    def test_one_that_cant_be_reached_keeps_its_own_reason(self, app: App, icloud: FakeMailServer) -> None:
        add(icloud, "Lab 1")
        reading(app, client=SignedOut())
        app.conn.execute("UPDATE sources SET last_error = 'its own trouble', failures = 1 WHERE kind = 'mail'")
        reading(app, 1, SignedOut())
        assert self.why(app) == "its own trouble"

    def test_with_nothing_waiting_a_mailbox_says_nothing_of_the_ai(self, app: App, icloud: FakeMailServer) -> None:
        app.do("document_add", name="One", content="One is due Friday at 5pm.")
        reading(app, client=SignedOut())
        for minute in range(1, 40):
            reading(app, minute, SignedOut())
            assert self.why(app) is None, minute


class TestReadItOnAMailboxNoLongerRead:
    """ "It's read on the next sync" was a promise nothing kept once the mailbox was removed."""

    def test_it_says_the_mailbox_isnt_read_any_more(self, app: App, icloud: FakeMailServer) -> None:
        icloud.mails[1] = plain_message("Ana <ana@gmail.com>", "Lunch", "Lunch today?", "lunch@gmail.com")
        reading(app)
        app.do("mail_app_forget", address=ICLOUD)
        with pytest.raises(FieldError, match="no longer reads this mailbox: connect it again"):
            app.do("mail_retry", id=app.table("raw_inputs")[0]["id"])

    def test_one_whose_text_friday_has_is_read_all_the_same(self, app: App, icloud: FakeMailServer) -> None:
        add(icloud, "HW1")
        reading(app)
        app.do("mail_app_forget", address=ICLOUD)
        app.do("mail_retry", id=app.table("raw_inputs")[0]["id"])  # it had nothing in it: asked again
        reading(app, 1)
        assert rows_of(app)["HW1"][0] == "extracted"

    def test_asked_for_it_is_read_within_the_minute_beside_another_mailbox(
        self, app: App, icloud: FakeMailServer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        icloud.mails[1] = plain_message("Ana <ana@gmail.com>", "Lunch", "Lunch today?", "lunch@gmail.com")
        server = FakeImap([])
        monkeypatch.setattr(imap_mail, "CONNECT", [lambda host: server if host == "imap.gmail.com" else icloud])
        app.do("gmail_app_set", address=GMAIL, password=GMAIL_PASSWORD)
        reading(app)
        (row,) = app.table("raw_inputs")
        app.do("mail_retry", id=row["id"])
        reading(app, 1)
        assert rows_of(app)["Lunch"][0] == "extracted"


class TestWhatTheBoxSays:
    """iCloud's and Outlook's boxes said "Reading me@icloud.com" while every reading was refused."""

    def test_a_mailbox_says_why_it_cant_be_read_and_when_it_last_was(self, app: App, icloud: FakeMailServer) -> None:
        (box,) = app.do("mail_app_accounts")
        assert box["last_error"] is None and box["last_sync"] is None
        reading(app)
        assert app.do("mail_app_accounts")[0]["last_sync"] == "2026-10-19T09:00"
        icloud.password = "changed-on-you"
        reading(app, 60)
        (box,) = app.do("mail_app_accounts")
        assert "didn't accept that address and password" in box["last_error"]


def test_a_refusal_that_isnt_about_a_message_still_fails_the_mailbox() -> None:
    """Outlook being down is the mailbox's failure, never "that message is gone"."""
    graph = FakeGraph("")
    graph.fail_next(503, times=9)
    reader = outlook.GraphMailService(TOKENS, {}, graph.transport, today=date(2026, 10, 20))
    with pytest.raises(ConnectorError):
        reader.read("AAkALg0001")


def test_the_mail_log_keeps_its_shape(app: App, icloud: FakeMailServer) -> None:
    add(icloud, "HW1")
    reading(app)
    (row,) = app.do("mail_log")
    assert json.loads(json.dumps(row))["why"] is None and row["status"] == "read"
