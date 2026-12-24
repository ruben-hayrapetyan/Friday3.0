"""Test users (H224–H227), black box through the updater's commands: a code typed in Settings → Updates is
checked with the site, sent with every look and download from then on, and brings the version the site offers test
users; a code the site doesn't know is said so; leaving keeps the version you have and is offered only everyone's
from then on. The site is a stand-in that answers as friday_hub/site.py does (the hub's own tests cover that one)."""

import io
import json
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from email.message import Message
from pathlib import Path

import pytest

from friday.commands import updates
from friday.core.items import FieldError
from friday.sync import updates as net
from tests.commands.helpers import App, new_app
from tests.commands.test_updates import FEED, finish, launch, version

CODE = "K7QF-29XM"


class Site:
    """Everyone's feed, and for Ana's code the test users' feed (their version on top, saying whose code it is)."""

    def __init__(self) -> None:
        self.everyone = [version("0.2.0", "Two."), version("0.1.0", "One.")]
        self.test = version("0.3.0", "Three, for test users.") | {
            "url": "https://site.example/test/Friday-0.3.0.dmg", "test": True}  # fmt: skip
        self.codes = {"K7QF29XM": "Ana"}
        self.asked: list[tuple[str, str | None]] = []
        self.down = False
        self.meanwhile: list = []  # what you do while it's looking, once each
        self.held: threading.Event | None = None  # set: each answer waits until it's let go
        self.invites_on = False  # a site from before invites (H233) answers /test/join and /test/swap with 404
        self.invites: dict[str, str] = {}  # invite → name; used ones leave
        self.keys: dict[str, str] = {}  # key → name
        self.joined: list[dict] = []  # each device that joined, as Friday described it
        self.had: list[str | None] = []  # the key each joining Friday said it had
        self.refuses: set[str] = set()  # downloads it hasn't any more, whoever asks
        self.after_refusing: Callable[[], None] = lambda: None

    def __call__(self, request: urllib.request.Request, timeout: int) -> io.BytesIO:
        sent = request.get_header("X-friday-test-user")
        key = request.get_header("X-friday-test-key")
        self.asked.append((request.full_url, sent or (key and "key")))
        if request.full_url.endswith(("/test/join", "/test/swap")):
            return self.invite_or_swap(request, sent)
        while self.meanwhile:
            self.meanwhile.pop(0)()
        if self.held is not None:
            self.held.wait(10)
        if self.down:
            raise OSError("no route to host")
        if request.full_url != FEED:
            theirs = key in self.keys or (sent or "").replace("-", "") in self.codes
            if request.full_url in self.refuses or ("/test/" in request.full_url and not theirs):
                self.after_refusing()
                raise urllib.error.HTTPError(request.full_url, 404, "Not Found", Message(), io.BytesIO(b""))
            return io.BytesIO(b"Friday 0.3.0's disk image")
        feed: dict = {"current": self.everyone[0]["version"], "versions": self.everyone}
        if key is not None:  # a wrong key gets exactly the public feed
            name = self.keys.get(key)
            if name:
                feed = {"current": "0.3.0", "versions": [self.test, *self.everyone], "test_user": name}
            return io.BytesIO(json.dumps(feed).encode())
        if sent is not None:
            name = self.codes.get(sent.replace("-", "").upper())
            feed["test_user"] = name
            if name:
                feed = feed | {"current": "0.3.0", "versions": [self.test, *self.everyone]}
        return io.BytesIO(json.dumps(feed).encode())

    def invite_or_swap(self, request: urllib.request.Request, code: str | None) -> io.BytesIO:
        refuse = lambda status, state: urllib.error.HTTPError(  # noqa: E731
            request.full_url, status, state, Message(), io.BytesIO(json.dumps({"state": state}).encode())
        )
        if not self.invites_on:
            raise refuse(404, "none")
        body = json.loads(request.data or b"{}")
        if request.full_url.endswith("/test/join"):
            self.had.append(request.get_header("X-friday-test-key"))
            name = self.invites.pop(body.get("invite", ""), None)
            if name is None:
                raise refuse(409, "used" if body.get("invite") == "used-invite-0000000" else "none")
        else:
            name = self.codes.get((code or "").replace("-", "").upper())
            if name is None:
                raise refuse(404, "none")
        key = f"key-{len(self.keys)}-" + "k" * 40
        self.keys[key] = name
        self.joined.append(body.get("device", {}))
        return io.BytesIO(json.dumps({"key": key, "name": name}).encode())


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Site]:
    serving = Site()
    monkeypatch.setattr("urllib.request.urlopen", serving)
    monkeypatch.setenv("FRIDAY_UPDATE_FEED", FEED)
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.1.0")
    monkeypatch.setenv("FRIDAY_UPDATE_DIR", str(tmp_path / "updates"))

    def unpack(image: Path, folder: Path) -> Path:
        (folder / "Friday.app" / "Contents" / "MacOS").mkdir(parents=True)
        return folder / "Friday.app"

    monkeypatch.setattr(net, "unpack", unpack)
    updates.RUNS.clear()
    yield serving
    updates.RUNS.clear()


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def join(app: App, code: str = CODE) -> dict:
    app.do("update_test_join", code=code)
    return finish(app)


def test_not_a_test_user_sends_no_code(app: App, site: Site) -> None:
    status = launch(app)
    assert status["test_user"] is None
    assert [v["version"] for v in status["versions"]] == ["0.2.0"]
    assert site.asked == [(FEED, None)]


def test_a_code_is_checked_with_the_site_and_brings_the_test_users_version(app: App, site: Site) -> None:
    launch(app)
    site.held = threading.Event()  # the site hasn't answered yet (18 Nov: on debian it sometimes had, and this failed)
    checking = app.do("update_test_join", code=" k7qf 29xm ")
    assert checking["state"] == "checking" and checking["test_user"] == {
        "code": CODE,
        "name": None,
        "known": None,
        "device": False,
    }
    site.held.set()
    done = finish(app)
    assert done["test_user"] == {"code": CODE, "name": "Ana", "known": True, "device": False}
    assert [(v["version"], v["test"]) for v in done["versions"]] == [("0.3.0", True), ("0.2.0", False)]
    assert done["popup"] is True
    assert site.asked[-1] == (FEED, CODE)


def test_a_code_the_site_doesnt_know_is_said_and_brings_nothing_new(app: App, site: Site) -> None:
    launch(app)
    done = join(app, "ZZZZ-ZZZZ")
    assert done["test_user"] == {"code": "ZZZZ-ZZZZ", "name": None, "known": False, "device": False}
    assert [v["version"] for v in done["versions"]] == ["0.2.0"]


def test_a_code_that_isnt_eight_letters_and_digits_is_refused_before_asking(app: App, site: Site) -> None:
    launch(app)
    for typed in ("", "K7QF", "K7QF-29XM-1", "K7QF-29X!"):
        with pytest.raises(FieldError, match="eight letters and digits"):
            app.do("update_test_join", code=typed)
    assert app.do("update_status")["test_user"] is None and len(site.asked) == 1


def test_the_code_goes_with_every_look_and_download_after(app: App, site: Site) -> None:
    launch(app)
    join(app)
    launch(app)  # a new launch, a day later: still a test user
    assert site.asked[-1] == (FEED, CODE)
    app.do("update_start")
    ready = finish(app)
    assert ready["state"] == "ready"
    assert site.asked[-1] == ("https://site.example/test/Friday-0.3.0.dmg", CODE)


def test_removed_in_the_hub_the_next_look_says_so_and_offers_only_everyones(app: App, site: Site) -> None:
    launch(app)
    join(app)
    del site.codes["K7QF29XM"]
    status = launch(app)
    assert status["test_user"] == {"code": CODE, "name": None, "known": False, "device": False}
    assert [v["version"] for v in status["versions"]] == ["0.2.0"]


def test_leaving_keeps_the_version_you_have_and_offers_only_everyones(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    launch(app)
    join(app)
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.3.0")  # updated to the test users' version
    launch(app)
    app.do("update_test_leave")
    left = finish(app)
    assert left["test_user"] is None and left["versions"] == [] and left["have"] == "0.3.0"
    assert site.asked[-1] == (FEED, None)


def test_a_test_version_downloading_as_you_leave_isnt_handed_to_the_mac_app(app: App, site: Site) -> None:
    """23 Dec, the audit: "You keep the version you have", and the download went on, then in."""
    launch(app)
    join(app)
    site.held = threading.Event()
    app.do("update_start")
    app.do("update_test_leave")
    site.held.set()
    left = finish(app)
    assert left["state"] == "idle" and left["staged"] is None and left["test_user"] is None
    assert [v["version"] for v in left["versions"]] == ["0.2.0"]


def waits_to_go_in(app: App, theirs: bool, site: Site) -> dict:
    """A test user, with their newest version downloaded and waiting: the test users' (`theirs`) or everyone's."""
    site.test["test"] = theirs
    launch(app)
    join(app)
    app.do("update_start")
    ready = finish(app)
    assert ready["state"] == "ready" and ready["versions"][0]["test"] is theirs
    return ready


def test_a_test_version_waiting_to_go_in_isnt_ready_from_the_moment_you_leave(app: App, site: Site) -> None:
    """23 Dec, the audit: the page has the Mac app drop what isn't ready any more, by the answer to leaving."""
    waits_to_go_in(app, True, site)
    site.held = threading.Event()  # the look that leaving asks for hasn't its answer yet
    left = app.do("update_test_leave")
    assert (left["state"], left["staged"]) == ("checking", None)
    site.held.set()
    left = finish(app)
    assert (left["state"], left["staged"]) == ("idle", None)
    assert [v["version"] for v in left["versions"]] == ["0.2.0"]
    app.do("update_test_join", code=CODE)  # Undo: offered again, to download anew
    back = finish(app)
    assert (back["state"], back["staged"], back["versions"][0]["version"]) == ("idle", None, "0.3.0")


@pytest.mark.parametrize("down", [False, True])
def test_everyones_version_waiting_to_go_in_waits_on_when_you_leave(app: App, site: Site, down: bool) -> None:
    """23 Dec, the audit: leaving looks for everyone's versions, and the look alone undid what waited, so the page had
    the Mac app drop it too."""
    ready = waits_to_go_in(app, False, site)
    site.everyone.insert(0, site.test)
    site.down = down
    for left in (app.do("update_test_leave"), finish(app)):
        assert (left["state"], left["staged"], left["popup"]) == ("ready", ready["staged"], False)
        assert left["test_user"] is None and left["versions"][0]["version"] == "0.3.0"


def test_everyones_version_waits_on_when_you_join_with_nothing_newer_there(app: App, site: Site) -> None:
    launch(app)
    app.do("update_start")
    ready = finish(app)
    assert ready["state"] == "ready"
    site.test = site.everyone[0]
    for joined in (app.do("update_test_join", code=CODE), finish(app)):
        assert (joined["state"], joined["staged"]) == ("ready", ready["staged"])


@pytest.mark.parametrize("state", ["ready", "downloading"])
def test_removed_in_the_hub_the_test_version_doesnt_go_in(app: App, site: Site, state: str) -> None:
    """The next look finds it, as leaving does at once."""
    if state == "ready":
        waits_to_go_in(app, True, site)
    else:
        launch(app)
        join(app)
        site.held = threading.Event()
        app.do("update_start")
    site.codes.clear()
    going, held, site.held = updates.run_for(app.conn).thread, site.held, None
    updates.check_due(app.conn, app.now_utc, 1)
    if held is not None:
        held.set()
    assert going is not None
    going.join(10)
    left = app.do("update_status")
    assert (left["state"], left["staged"]) == ("idle", None) and left["test_user"]["known"] is False


# 24 Dec, the user's answer: what waits is dropped for someone removed as a test user too. The look that hears of it
# undid "ready", and the page has the Mac app let go of it; but a page loaded afresh since it handed the version over
# has nothing to undo, nor has a server started again since, and the Mac app put it in as Friday quit.


def waits_on_disk(app: App, theirs: bool, site: Site) -> Path:
    staged = Path(waits_to_go_in(app, theirs, site)["staged"])
    assert staged.is_dir()
    return staged


@pytest.mark.parametrize("since", ["", "the server started again"])
@pytest.mark.parametrize("by", ["you", "the job"])
def test_removed_in_the_hub_what_waited_is_gone_from_the_computer(app: App, site: Site, by: str, since: str) -> None:
    staged = waits_on_disk(app, True, site)
    if since:
        updates.RUNS.clear()
    site.codes.clear()
    if by == "you":
        app.do("update_check")
        finish(app)
    else:
        updates.check_due(app.conn, app.now_utc, 1)
    assert not staged.exists(), "whoever still holds it has nothing to put in"
    left = app.do("update_status")
    assert (left["state"], left["staged"], left["test_user"]["known"]) == ("idle", None, False)
    assert [v["version"] for v in left["versions"]] == ["0.2.0"], "and what's offered is everyone's"


def test_only_versions_folders_are_ever_thrown_away(app: App, site: Site, tmp_path: Path) -> None:
    """With what one that stopped here had left on its way out."""
    folder = tmp_path / "updates"
    for name in ("0.1.5", ".unused-0.1.5", ".unused-0.1.4", "Photos", ".unused-things", "0.2.0"):
        (folder / name / "inside").mkdir(parents=True)
    (folder / "notes.txt").write_text("yours")
    launch(app)  # offers 0.2.0
    for thread in [t for t in threading.enumerate() if t.name == "update-unused"]:
        thread.join(10)
    assert sorted(f.name for f in folder.iterdir()) == [".unused-things", "0.2.0", "Photos", "notes.txt"]


def test_removed_while_offline_its_dropped_when_friday_is_next_told(app: App, site: Site) -> None:
    staged = waits_on_disk(app, True, site)
    site.codes.clear()
    site.down = True
    for _ in range(2):
        updates.check_due(app.conn, app.now_utc, 1)
        still = app.do("update_status")
        assert (still["state"], still["staged"], still["test_user"]["known"]) == ("ready", str(staged), True)
    assert staged.is_dir()
    site.down = False
    updates.check_due(app.conn, app.now_utc, 1)
    assert not staged.exists() and app.do("update_status")["state"] == "idle"


@pytest.mark.parametrize("down", [False, True])
def test_leaving_what_waited_is_gone_at_once(app: App, site: Site, down: bool) -> None:
    staged = waits_on_disk(app, True, site)
    site.down = down
    app.do("update_test_leave")
    assert not staged.exists()
    finish(app)


@pytest.mark.parametrize("how", ["removed", "left"])
def test_everyones_version_that_waits_is_never_dropped_with_the_test(app: App, site: Site, how: str) -> None:
    staged = waits_on_disk(app, False, site)
    site.everyone.insert(0, site.test)
    if how == "removed":
        site.codes.clear()
        updates.check_due(app.conn, app.now_utc, 1)
    else:
        app.do("update_test_leave")
        finish(app)
    after = app.do("update_status")
    assert staged.is_dir() and (after["state"], after["staged"]) == ("ready", str(staged))


def test_one_who_was_removed_takes_everyones_version_and_it_waits_through_every_look(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On the two lines, where everyone's number is the lower one, with the key the site no longer knows still sent."""
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.9.3.1")
    site.everyone = [version("0.8.4.0", "Everyone's.")]
    site.test = version("0.9.4.1", "Test users'.") | {
        "url": "https://site.example/test/Friday-0.9.4.1.dmg",
        "test": True,
    }
    theirs = waits_on_disk(app, True, site)
    site.codes.clear()
    updates.check_due(app.conn, app.now_utc, 1)
    assert not theirs.exists()
    app.do("update_start")
    ready = finish(app)
    assert ready["state"] == "ready" and "/0.8.4.0/" in ready["staged"]
    for _ in range(2):
        updates.check_due(app.conn, app.now_utc, 1)
        after = app.do("update_status")
        assert (after["state"], after["staged"]) == ("ready", ready["staged"]) and Path(ready["staged"]).is_dir()


def test_a_version_dropped_can_be_had_again(app: App, site: Site) -> None:
    waits_on_disk(app, True, site)
    app.do("update_test_leave")
    finish(app)
    join(app)
    app.do("update_start")
    again = finish(app)
    assert again["state"] == "ready" and Path(again["staged"]).is_dir()


# Update pressed in the hour before Friday hears of it: the site refuses the download, and Friday said it hadn't
# finished, to check the connection and press Update again, and went on offering it.


@pytest.mark.parametrize("how", ["removed", "taken back"])
def test_a_download_the_site_refuses_is_looked_into_at_once(app: App, site: Site, how: str) -> None:
    launch(app)
    join(app)
    if how == "removed":
        site.codes.clear()
    else:  # in the hub: test users have none now, and Ana is one still
        site.refuses = {site.test["url"]}
        site.test = version("0.1.0", "The one you have.") | {"test": True}
    app.do("update_start")
    said = finish(app)
    assert said["message"] == "Friday 0.3.0 isn't offered to you any more, so nothing was downloaded."
    assert (said["state"], said["staged"]) == ("idle", None)
    assert [v["version"] for v in said["versions"]] == ["0.2.0"]
    assert said["test_user"]["known"] is (how == "taken back")


def test_one_the_site_refuses_and_still_offers_is_a_download_that_didnt_finish(app: App, site: Site) -> None:
    launch(app)
    join(app)
    site.refuses = {site.test["url"]}
    app.do("update_start")
    said = finish(app)
    assert said["state"] == "failed" and "press Update again" in said["message"]
    assert said["versions"][0]["version"] == "0.3.0"


def test_a_refused_download_with_the_site_then_out_of_reach_says_only_that_it_didnt_finish(
    app: App, site: Site
) -> None:
    launch(app)
    join(app)
    site.refuses = {site.test["url"]}
    site.after_refusing = lambda: setattr(site, "down", True)
    app.do("update_start")
    said = finish(app)
    assert said["state"] == "failed" and "press Update again" in said["message"]


def test_a_site_out_of_reach_keeps_the_code_to_check_next_time(app: App, site: Site) -> None:
    launch(app)
    site.down = True
    failed = join(app)
    assert failed["test_user"] == {"code": CODE, "name": None, "known": None, "device": False}
    assert "Couldn't reach Friday's site" in failed["message"]
    site.down = False
    assert launch(app)["test_user"] == {"code": CODE, "name": "Ana", "known": True, "device": False}


def test_a_copy_that_doesnt_look_for_updates_cant_join(app: App, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FRIDAY_UPDATE_FEED")
    with pytest.raises(FieldError, match="doesn't look for updates"):
        app.do("update_test_join", code=CODE)


def test_the_code_is_kept_with_the_data_not_the_app(app: App, site: Site) -> None:
    launch(app)
    join(app)
    updates.RUNS.clear()  # Friday quits and opens again
    assert app.do("update_status")["test_user"] == {"code": CODE, "name": "Ana", "known": True, "device": False}


# 18 Nov: the system test saw the code known before the versions it brings (each write was its own commit), and a
# look still going when you left would write your code back.


def test_leaving_while_it_looks_with_the_code_isnt_undone_by_that_look(app: App, site: Site, tmp_path: Path) -> None:
    launch(app)
    join(app)
    other = new_app(tmp_path)  # the page, on its own connection, while the job's look is out
    site.meanwhile.append(lambda: other.do("update_test_leave"))
    updates.RUNS.clear()
    launch(app)  # its answer, for the code you had, is dropped
    status = finish(app)  # and the look leaving started, without it
    assert status["test_user"] is None
    assert [v["version"] for v in status["versions"]] == ["0.2.0"]


def test_joining_while_a_look_without_the_code_is_out_looks_again_with_it(app: App, site: Site, tmp_path: Path) -> None:
    launch(app)
    other = new_app(tmp_path)
    site.meanwhile.append(lambda: other.do("update_test_join", code=CODE))
    app.do("update_check")
    done = finish(app)
    assert done["test_user"] == {"code": CODE, "name": "Ana", "known": True, "device": False}
    assert [v["version"] for v in done["versions"]] == ["0.3.0", "0.2.0"]
    # the feed asked without the code, then with it (a site from before invites refused the swap in between)
    assert [a for a in site.asked if a[0] == FEED][-2:] == [(FEED, None), (FEED, CODE)]


def test_leaving_stops_offering_the_test_users_version_at_once(app: App, site: Site) -> None:
    launch(app)
    join(app)
    site.down = True  # the look after leaving can't reach the site
    app.do("update_test_leave")
    left = finish(app)
    assert left["test_user"] is None and [v["version"] for v in left["versions"]] == ["0.2.0"]


def test_a_site_that_says_nothing_of_the_code_doesnt_know_it(app: App, site: Site, monkeypatch) -> None:  # noqa: ANN001
    """18 Nov, seen on a demo: the site before test users answers without `test_user`, and the row said the code would
    be checked the next time Friday looked, just after it had."""
    launch(app)
    answered = Site.__call__

    def silent(self: Site, request, timeout):  # noqa: ANN001, ANN202
        feed = json.loads(answered(self, request, timeout).read())
        feed.pop("test_user", None)
        return io.BytesIO(json.dumps(feed).encode())

    monkeypatch.setattr(Site, "__call__", silent)
    assert join(app)["test_user"] == {"code": CODE, "name": None, "known": False, "device": False}


def test_only_you_can_join_or_leave_never_an_assistants_token(app: App, site: Site) -> None:
    """Which versions this Friday is offered is yours to choose: an assistant (MCP or the HTTP API with its token)
    never signs you up for test versions or takes you off them."""
    from friday.commands.registry import YOURS_ONLY

    assert {"update_test_join", "update_test_leave", "update_test_invite"} <= YOURS_ONLY
    launch(app)
    app.actor = "mcp:claude"
    # 23 Dec, the audit: the invite, the newer way in, was left out: an assistant that came across one could use it
    asked = (
        ("update_test_join", {"code": CODE}),
        ("update_test_leave", {}),
        ("update_test_invite", {"invite": INVITE}),
    )
    for name, payload in asked:
        with pytest.raises(FieldError, match="Only you can do that"):
            app.do(name, **payload)


# Invites and device keys (H233)

INVITE = "Inv1te-abcdefghijklmnop"


@pytest.mark.parametrize(
    "pasted",
    [f"https://site.example/join#{INVITE}", f"friday://join?invite={INVITE}", INVITE, f"  {INVITE}\n"],
)
def test_an_invite_joins_this_device_with_its_own_key(app: App, site: Site, pasted: str) -> None:
    """The link as sent, Friday's own friday://join, or the invite alone: the site swaps it once for this device's key,
    kept here and sent with each look; the page learns only that there is one."""
    launch(app)
    site.invites_on, site.invites[INVITE] = True, "Ana"
    app.do("update_test_invite", invite=pasted)
    done = finish(app)
    assert done["test_user"] == {"code": None, "name": "Ana", "known": True, "device": True}
    assert [v["version"] for v in done["versions"]] == ["0.3.0", "0.2.0"]
    assert site.asked[-1] == (FEED, "key")  # the look after joining sent the key
    (device,) = site.joined
    assert device["name"] and device["system"]  # what the hub lists it as
    assert "key-" not in json.dumps(app.do("update_status"))  # the key never goes to the page


@pytest.mark.parametrize(
    ("invite", "said"),
    [("used-invite-0000000", "this invite was used already"), ("no-such-invite-0000", "paste the whole link")],
)
def test_an_invite_the_site_refuses_says_why(app: App, site: Site, invite: str, said: str) -> None:
    launch(app)
    site.invites_on = True
    with pytest.raises(FieldError, match=said):
        app.do("update_test_invite", invite=invite)
    assert app.do("update_status")["test_user"] is None
    with pytest.raises(FieldError, match="paste the whole invite link"):
        app.do("update_test_invite", invite="hi")


def test_a_code_from_before_is_swapped_for_a_key_on_the_next_look(app: App, site: Site) -> None:
    launch(app)
    join(app)  # a code, as test users joined before invites
    site.invites_on = True  # the site now has invites
    app.do("update_check")
    done = finish(app)
    assert done["test_user"] == {"code": None, "name": "Ana", "known": True, "device": True}
    assert site.asked[-2:] == [("https://site.example/test/swap", CODE), (FEED, "key")]


def test_an_invite_opened_after_a_swap_says_which_key_this_mac_had(app: App, site: Site) -> None:
    """21 Nov, the hub: a Mac that swapped its code and then opened an invite showed twice. Joining sends the key it
    had, so the site puts the new one in its place."""
    launch(app)
    join(app)  # a code from before
    site.invites_on, site.invites[INVITE] = True, "Ana"
    app.do("update_check")
    finish(app)  # swapped for a key
    (swapped,) = site.keys
    app.do("update_test_invite", invite=INVITE)
    finish(app)
    assert site.had == [swapped]


def test_a_first_invite_says_no_key(app: App, site: Site) -> None:
    launch(app)
    site.invites_on, site.invites[INVITE] = True, "Ana"
    app.do("update_test_invite", invite=INVITE)
    finish(app)
    assert site.had == [None]


def test_a_removed_devices_key_is_no_longer_a_test_users(app: App, site: Site) -> None:
    """Its key gets the public feed, which names nobody: offered only everyone's versions from then on."""
    launch(app)
    site.invites_on, site.invites[INVITE] = True, "Ana"
    app.do("update_test_invite", invite=INVITE)
    finish(app)
    site.keys.clear()  # removed in the hub
    app.do("update_check")
    done = finish(app)
    assert done["test_user"] == {"code": None, "name": None, "known": False, "device": True}
    assert [v["version"] for v in done["versions"]] == ["0.2.0"]


# 28 Nov, the user: someone removed as a test user in the hub still saw "test user" in their Friday: it looked once a
# day. A test user's Friday looks every hour; everyone else's still once a day (H208).


def test_a_test_users_friday_looks_every_hour(app: App, site: Site) -> None:
    launch(app)
    join(app)
    assert not updates.due(app.conn, app.now_utc + updates.HOUR_MIN - 1, 1)
    assert updates.due(app.conn, app.now_utc + updates.HOUR_MIN, 1)


def test_a_test_device_with_a_key_looks_every_hour_too(app: App, site: Site) -> None:
    launch(app)
    site.invites_on, site.invites[INVITE] = True, "Ana"
    app.do("update_test_invite", invite=INVITE)
    finish(app)
    assert updates.due(app.conn, app.now_utc + updates.HOUR_MIN, 1)


def test_everyone_elses_friday_still_looks_once_a_day(app: App, site: Site) -> None:
    launch(app)
    assert not updates.due(app.conn, app.now_utc + updates.HOUR_MIN, 1)
    assert not updates.due(app.conn, app.now_utc + updates.DAY_MIN - 1, 1)
    assert updates.due(app.conn, app.now_utc + updates.DAY_MIN, 1)


def test_after_leaving_it_looks_once_a_day_again(app: App, site: Site) -> None:
    launch(app)
    join(app)
    app.do("update_test_leave")
    assert not updates.due(app.conn, app.now_utc + updates.HOUR_MIN, 1)


@pytest.mark.parametrize("how", ["code", "key"])
def test_removed_in_the_hub_its_friday_says_so_within_the_hour(app: App, site: Site, how: str) -> None:
    """The hub removes them; an hour on, the look that's due finds it and the page says they're no longer known."""
    launch(app)
    if how == "code":
        join(app)
    else:
        site.invites_on, site.invites[INVITE] = True, "Ana"
        app.do("update_test_invite", invite=INVITE)
        finish(app)
    site.codes.clear()
    site.keys.clear()
    later = app.now_utc + updates.HOUR_MIN
    assert updates.due(app.conn, later, 1)
    updates.check_due(app.conn, later, 1)
    assert app.do("update_status")["test_user"]["known"] is False
