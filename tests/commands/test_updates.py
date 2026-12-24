"""Friday's own updater as the page uses it (commands/updates.py), black box through
its commands and the `updates` job. The update feed and the disk image are stand-ins; unpacking is faked here (it's
tested on a real disk image in tests/sync/test_updates.py). Each test is one Friday: a new launch is a new run."""

import hashlib
import io
import json
import os
import sqlite3
import threading
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

from friday.commands import updates
from friday.core.items import FieldError
from friday.server.jobs import look_for_updates
from friday.sync import updates as net
from tests.commands.helpers import App, new_app

FEED = "https://site.example/updates.json"
IMAGE = b"Friday 0.3.0's disk image"


def version(number: str, summary: str, image: bytes = IMAGE) -> dict:
    return {"version": number, "released": "2026-11-07", "url": f"https://site.example/downloads/Friday-{number}.dmg",
            "sha256": hashlib.sha256(image).hexdigest(), "bytes": len(image), "minimum_macos": "14.0",
            "notes": {"summary": summary, "new": [f"New in {number}"], "changed": [],
                      "fixed": [f"Fixed in {number}"]}}  # fmt: skip


class Site:
    """The update feed and disk images as the site serves them."""

    def __init__(self) -> None:
        self.versions = [version("0.3.0", "Three."), version("0.2.0", "Two."), version("0.1.0", "One.")]
        self.image = IMAGE
        self.down = False

    def __call__(self, request: urllib.request.Request, timeout: int) -> io.BytesIO:
        mine = os.environ["FRIDAY_APP_VERSION"]
        assert request.get_header("User-agent") == f"Friday/{mine} (Mac)"  # the version it is, never Python's name
        url = request.full_url
        if self.down:
            raise OSError("no route to host")
        if url == FEED:
            return io.BytesIO(json.dumps({"current": self.versions[0]["version"], "versions": self.versions}).encode())
        return io.BytesIO(self.image)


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


def launch(app: App) -> dict:
    """Friday opens: a new run, and the job loop's first look."""
    updates.RUNS.clear()
    look_for_updates(app.conn, app.now_utc, {}, Hub(), None, Path("."), 1)
    return app.do("update_status")


class Hub:
    def __init__(self) -> None:
        self.sent: list[str] = []

    def publish(self, event: str) -> None:
        self.sent.append(event)


def finish(app: App) -> dict:
    run = updates.run_for(app.conn)
    assert run.thread is not None
    run.thread.join(10)
    return app.do("update_status")


def test_a_build_without_the_feed_never_looks_and_says_so(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("FRIDAY_UPDATE_FEED")
    status = launch(app)
    assert status["checks"] is False and status["versions"] == [] and status["popup"] is False
    with pytest.raises(FieldError, match="doesn't look for updates"):
        app.do("update_check")
    assert app.do("update_status")["last_checked"] is None


def test_at_launch_it_finds_every_newer_version_with_its_notes_and_asks(app: App, site: Site) -> None:
    status = launch(app)
    assert status["checks"] and status["have"] == "0.1.0" and status["last_checked"] == "2026-10-19T09:00-04:00"
    assert [v["version"] for v in status["versions"]] == ["0.3.0", "0.2.0"]
    assert status["versions"][0]["summary"] == "Three." and status["versions"][1]["fixed"] == ["Fixed in 0.2.0"]
    assert status["popup"] is True and status["whats_new"] == []


# H209 (15 Nov): Later put every version off until the server restarted, which could be weeks


def test_later_puts_that_version_off_until_the_same_time_tomorrow(app: App, site: Site) -> None:
    launch(app)
    assert app.do("update_later")["popup"] is False
    assert launch(app)["popup"] is False  # a restart doesn't bring it back early
    app.at("2026-10-20T08:59")
    assert app.do("update_status")["popup"] is False
    app.at("2026-10-20T09:00")
    assert app.do("update_status")["popup"] is True


def test_a_newer_version_than_the_one_put_off_asks_at_once(app: App, site: Site) -> None:
    launch(app)
    app.do("update_later")
    site.versions.insert(0, version("0.4.0", "Four."))
    app.at("2026-10-19T10:00")
    app.do("update_check")
    done = finish(app)
    assert done["popup"] is True and done["versions"][0]["version"] == "0.4.0"


def test_up_to_date_shows_no_popup(app: App, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.3.0")
    status = launch(app)
    assert status["versions"] == [] and status["popup"] is False and status["last_checked"] is not None


def test_check_now_looks_in_the_background(app: App, site: Site) -> None:
    updates.RUNS.clear()
    assert app.do("update_check")["state"] in ("checking", "idle")
    done = finish(app)
    assert done["state"] == "idle" and [v["version"] for v in done["versions"]] == ["0.3.0", "0.2.0"]


def test_update_downloads_checks_and_unpacks_the_newest_for_the_mac_app(app: App, site: Site, tmp_path: Path) -> None:
    launch(app)
    started = app.do("update_start")
    assert started["state"] in ("downloading", "ready") and started["popup"] is False
    ready = finish(app)
    assert ready["state"] == "ready" and ready["progress"] == 1.0
    assert ready["staged"] == str(tmp_path / "updates" / "0.3.0" / "Friday.app") and ready["restart"] == "now"
    assert not (tmp_path / "updates" / "0.3.0" / "Friday-0.3.0.dmg").exists()  # the image let go once unpacked
    app.do("settings_set", key="updates", value={"restart": "quit"})
    assert app.do("update_status")["restart"] == "quit"


def test_a_download_that_couldnt_be_unpacked_isnt_kept(
    app: App, site: Site, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """23 Dec, an audit: it stayed until Friday's next start, and a disk too full to unpack it had less room yet."""

    def fails(image: Path, folder: Path) -> Path:
        raise net.UpdateError("couldn't unpack the new version; press Update to try again")

    monkeypatch.setattr(net, "unpack", fails)
    launch(app)
    app.do("update_start")
    failed = finish(app)
    assert failed["state"] == "failed" and failed["message"].startswith("Couldn't unpack")
    assert list((tmp_path / "updates" / "0.3.0").iterdir()) == []


def test_a_download_that_isnt_the_published_file_fails_plainly(app: App, site: Site) -> None:
    launch(app)
    site.image = b"tampered"
    app.do("update_start")
    failed = finish(app)
    assert failed["state"] == "failed" and failed["staged"] is None
    assert failed["message"] == "The download isn't the file the site published (its checksum differs)."
    assert failed["popup"] is True  # the popup says what went wrong and offers Update again


@pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")
def test_stop_ends_a_download_and_changes_nothing(app: App, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    """21 Nov: the stand-in download took no test user's code or key, so the download died at once of a TypeError
    (only a warning) and stopping was never tried on a download under way."""
    launch(app)
    gate = threading.Event()
    real = net.download

    def slow(entry: dict, folder: Path, progress, cancelled, version, **asked):  # noqa: ANN001, ANN003, ANN202
        gate.wait(5)
        return real(entry, folder, progress=progress, cancelled=cancelled, version=version, **asked)

    monkeypatch.setattr(net, "download", slow)
    app.do("update_start")
    gate.set()
    stopped = app.do("update_stop")
    assert stopped["state"] in ("idle", "ready")
    if stopped["state"] == "idle":
        assert stopped["message"] == "Stopped. Nothing was changed." and stopped["staged"] is None


class Unpacking:
    """A new version whose unpacking lasts until it's let go on."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.begun, self.on, self.times = threading.Event(), threading.Event(), 0
        self.real = net.unpack
        monkeypatch.setattr(net, "unpack", self)

    def __call__(self, image: Path, folder: Path) -> Path:
        self.times += 1
        self.begun.set()
        assert self.on.wait(20)
        return self.real(image, folder)


def let_go_on(app: App, unpacking: Unpacking) -> dict:
    unpacking.on.set()
    return finish(app)


def test_stop_while_it_unpacks_is_at_once_and_leaves_nothing_ready(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    """23 Dec, the last audit: it said "Stopped. Nothing was changed.", ten seconds later, and then the version was
    ready anyway (put in by itself, on Linux)."""
    launch(app)
    unpacking = Unpacking(monkeypatch)
    app.do("update_start")
    assert unpacking.begun.wait(20)
    asked = time.monotonic()
    stopped = app.do("update_stop")
    assert time.monotonic() - asked < 3, "Stop answers at once"
    assert stopped["state"] == "idle" and stopped["message"] == "Stopped. Nothing was changed."
    after = let_go_on(app, unpacking)
    assert after["state"] == "idle" and after["staged"] is None and after["message"] == "Stopped. Nothing was changed."
    assert not (updates.staging_folder() / "0.3.0").exists(), "what was unpacked is gone"


def test_update_pressed_again_while_a_stopped_one_unpacks(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    launch(app)
    unpacking = Unpacking(monkeypatch)
    app.do("update_start")
    assert unpacking.begun.wait(20)
    app.do("update_stop")
    assert app.do("update_start")["state"] == "downloading"
    ready = let_go_on(app, unpacking)
    assert ready["state"] == "ready" and Path(ready["staged"]).is_dir(), "the second one's, not swept by the first"
    assert unpacking.times == 2


def test_stop_once_its_ready_changes_nothing(app: App, site: Site) -> None:
    launch(app)
    app.do("update_start")
    ready = finish(app)
    assert ready["state"] == "ready"
    assert app.do("update_stop")["staged"] == ready["staged"] and app.do("update_status")["state"] == "ready"


def test_after_updating_what_changed_shows_once(app: App, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    launch(app)  # 0.1.0 runs and reads the feed (its notes are kept)
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.3.0")
    after = launch(app)  # the new version's first launch
    assert [v["version"] for v in after["whats_new"]] == ["0.3.0", "0.2.0"]
    assert after["whats_new"][1]["new"] == ["New in 0.2.0"] and after["popup"] is False
    assert app.do("whats_new_seen")["whats_new"] == []
    assert launch(app)["whats_new"] == []


def test_a_new_users_first_launch_has_nothing_to_tell(app: App, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.3.0")
    assert launch(app)["whats_new"] == []


def test_it_looks_at_launch_then_again_a_day_later(app: App, site: Site) -> None:
    # H208 (15 Nov): once a month left a new version unseen for weeks, Friday's server running all the while
    launch(app)
    assert not updates.due(app.conn, app.now_utc + 60, 1)
    assert not updates.due(app.conn, app.now_utc + updates.DAY_MIN - 1, 1)
    assert updates.due(app.conn, app.now_utc + updates.DAY_MIN, 1)


def test_an_unreachable_site_is_said_in_settings_not_raised(app: App, site: Site) -> None:
    site.down = True
    status = launch(app)
    assert status["message"].startswith("Couldn't look for an update: couldn't reach Friday's site")
    assert status["popup"] is False and status["last_checked"] is None


def test_a_copy_that_cant_replace_itself_says_so_before_downloading(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    shut = tmp_path / "Applications"
    (shut / "Friday.app").mkdir(parents=True)
    shut.chmod(0o555)
    monkeypatch.setenv("FRIDAY_APP_PATH", str(shut / "Friday.app"))
    launch(app)
    try:
        with pytest.raises(FieldError, match="can't replace Friday in .*download the new version from the site"):
            app.do("update_start")
        assert app.do("update_status")["state"] == "idle"
    finally:
        shut.chmod(0o755)


def test_a_look_a_day_later_clears_a_failed_downloads_message(app: App, site: Site) -> None:
    launch(app)
    site.image = b"tampered"
    app.do("update_start")
    assert finish(app)["state"] == "failed"
    look_for_updates(app.conn, app.now_utc + updates.DAY_MIN, {}, Hub(), None, Path("."), 1)  # the same run
    status = app.do("update_status")
    assert status["state"] == "idle" and status["message"] is None


def test_a_copy_that_doesnt_know_its_version_never_reaches_the_site(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("FRIDAY_APP_VERSION")
    status = launch(app)
    assert status["versions"] == [] and status["last_checked"] is None and status["message"] is None


def test_up_to_date_there_is_nothing_to_download(app: App, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.3.0")
    launch(app)
    with pytest.raises(FieldError, match="there's no newer version to download"):
        app.do("update_start")


# 19 Nov, a user: "checked just now" every time they opened Settings → Updates. The time was sent as Friday's clock
# without its zone, and the page read it in the Mac's own: with Friday's zone ahead of the Mac's, the last look was
# hours in the future, which reads as "just now".


def test_when_it_last_looked_says_its_zone_so_any_clock_reads_the_same_moment(app: App, site: Site) -> None:
    from datetime import datetime, timedelta

    app.do("settings_set", key="time", value={"timezone": "Asia/Tokyo", "horizon_days": 7})
    said = launch(app)["last_checked"]
    looked = datetime.fromisoformat(said)
    assert looked.utcoffset() == timedelta(hours=9)  # Tokyo's clock, saying so
    assert said == "2026-10-19T22:00+09:00"  # Monday 9:00 in New York is 22:00 in Tokyo: the same moment


# 22 Dec, found while testing Friday for Linux: a look or a download that ended in anything but the updater's own
# errors (the database busy, a full disk) left the state "checking" or "downloading" for good, so Settings waited
# forever and every later look was ignored until Friday restarted.


@pytest.mark.parametrize(
    "wrong", [sqlite3.OperationalError("database is locked"), OSError(28, "No space left on device"), KeyError("x")]
)
def test_a_look_that_ends_badly_says_so_and_the_next_one_works(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch, wrong: Exception
) -> None:
    launch(app)
    works = updates.check

    def fails(*args: object, **kwargs: object) -> bool:
        raise wrong

    monkeypatch.setattr(updates, "check", fails)
    app.do("update_check")
    updates.run_for(app.conn).thread.join(10)
    status = app.do("update_status")
    assert status["state"] == "failed" and status["message"] == "Friday couldn't look for an update. Try again."
    monkeypatch.setattr(updates, "check", works)
    app.do("update_check")
    updates.run_for(app.conn).thread.join(10)
    status = app.do("update_status")
    assert status["state"] == "idle" and status["message"] is None and status["versions"]


@pytest.mark.parametrize(
    "wrong", [sqlite3.OperationalError("database is locked"), OSError(28, "No space left on device")]
)
def test_a_download_that_ends_badly_says_so_and_the_next_one_works(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch, wrong: Exception
) -> None:
    launch(app)
    works = updates.fetch

    def fails(*args: object, **kwargs: object) -> None:
        raise wrong

    monkeypatch.setattr(updates, "fetch", fails)
    app.do("update_start")
    updates.run_for(app.conn).thread.join(10)
    status = app.do("update_status")
    assert status["state"] == "failed" and status["message"] == "Friday couldn't download the update. Try again."
    monkeypatch.setattr(updates, "fetch", works)
    app.do("update_start")
    updates.run_for(app.conn).thread.join(10)
    assert app.do("update_status")["state"] == "ready"


# 23 Dec, the audit: a look and a download shared one state. A look wiped a version waiting for you to quit, which was
# offered and downloaded all over again, and hid a download begun while it looked, its Stop with it; a failed look's
# words stayed after one that worked; and the popup closed under your pointer each time the window looked by itself.


class Slowly:
    """The updater's look or download, as it is, but held until it's let go on."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, what: str) -> None:
        self.begun, self.on, self.times, self.real = threading.Event(), threading.Event(), 0, getattr(net, what)
        monkeypatch.setattr(net, what, self)

    def __call__(self, *args: object, **asked: object) -> object:
        self.times += 1
        self.begun.set()
        assert self.on.wait(20)
        return self.real(*args, **asked)


def ready_for_later(app: App) -> dict:
    app.do("settings_set", key="updates", value={"restart": "quit"})
    launch(app)
    app.do("update_start")
    ready = finish(app)
    assert ready["state"] == "ready" and ready["staged"]
    return ready


def job_looks(app: App) -> dict:
    look_for_updates(app.conn, app.now_utc, {}, Hub(), None, Path("."), 1)
    return app.do("update_status")


@pytest.mark.parametrize("by", ["you", "the job"])
@pytest.mark.parametrize("down", [False, True])
def test_a_version_waiting_for_you_to_quit_waits_on_through_a_look(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch, by: str, down: bool
) -> None:
    ready = ready_for_later(app)
    downloads = Slowly(monkeypatch, "download")
    downloads.on.set()
    site.down = down
    app.now_utc += updates.DAY_MIN
    if by == "you":
        looking = app.do("update_check")  # the page does this by itself on opening and after six hours
        assert (looking["state"], looking["staged"], looking["popup"]) == ("ready", ready["staged"], False)
        after = finish(app)
    else:
        after = job_looks(app)
    assert (after["state"], after["staged"], after["popup"]) == ("ready", ready["staged"], False)
    assert (after["message"] is not None) is down and (after["last_checked"] != ready["last_checked"]) is not down
    assert app.do("update_start")["state"] == "ready" and downloads.times == 0  # not downloaded a second time


@pytest.mark.parametrize("by", ["you", "the job"])
def test_a_newer_version_than_the_one_waiting_is_offered(app: App, site: Site, by: str) -> None:
    ready_for_later(app)
    site.versions.insert(0, version("0.4.0", "Four."))
    app.now_utc += updates.DAY_MIN  # the job looks once a day
    if by == "you":
        app.do("update_check")
    after = finish(app) if by == "you" else job_looks(app)
    assert (after["state"], after["staged"], after["popup"]) == ("idle", None, True)
    assert after["versions"][0]["version"] == "0.4.0"
    app.do("update_start")
    assert "0.4.0" in finish(app)["staged"]


def test_the_one_waiting_taken_back_by_the_site_isnt_said_to_be_ready(app: App, site: Site) -> None:
    """The headline names the newest version there is: 0.2.0 was never downloaded."""
    ready_for_later(app)
    del site.versions[0]
    app.do("update_check")
    after = finish(app)
    assert (after["state"], after["staged"], after["versions"][0]["version"]) == ("idle", None, "0.2.0")


def test_a_failed_looks_words_go_with_the_next_that_works(app: App, site: Site) -> None:
    site.down = True
    assert launch(app)["message"].startswith("Couldn't look for an update")
    site.down = False
    assert job_looks(app)["message"] is None  # was still there, under "Looked just now"


def test_a_look_that_fails_says_it_failed_whoever_asked(app: App, site: Site) -> None:
    # 24 Dec, the audit: the daily look's failure left it "idle", and Settings said "Friday is up to date" over why not
    site.down = True
    assert launch(app)["state"] == "failed"
    app.do("update_check")
    assert finish(app)["state"] == "failed"
    site.down = False
    after = job_looks(app)
    assert (after["state"], after["message"], after["popup"]) == ("idle", None, True)


def test_a_look_that_fails_leaves_what_a_download_said(app: App, site: Site) -> None:
    launch(app)
    site.image = b"tampered"
    app.do("update_start")
    why = finish(app)["message"]
    site.down = True
    after = job_looks(app)
    assert (after["state"], after["message"]) == ("failed", why)


def test_stopped_is_said_until_you_look_again(app: App, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    launch(app)
    unpacking = Unpacking(monkeypatch)
    app.do("update_start")
    assert unpacking.begun.wait(20)
    app.do("update_stop")
    let_go_on(app, unpacking)
    assert job_looks(app)["message"] == "Stopped. Nothing was changed."
    app.do("update_check")
    assert finish(app)["message"] is None


def test_the_popup_stays_up_while_friday_looks(app: App, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    launch(app)
    looks = Slowly(monkeypatch, "fetch_feed")
    looking = app.do("update_check")
    assert (looking["state"], looking["popup"]) == ("checking", True)
    app.do("update_later")
    assert app.do("update_status")["popup"] is False  # one you put off stays put off
    looks.on.set()
    assert finish(app)["state"] == "idle"


def test_a_look_asked_for_twice_is_made_once(app: App, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    launch(app)
    looks = Slowly(monkeypatch, "fetch_feed")
    app.do("update_check")
    app.do("update_check")
    looks.on.set()
    finish(app)
    assert looks.times == 1


@pytest.mark.parametrize("down", [False, True])
def test_update_pressed_while_it_looks_is_shown_downloading_until_its_done(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch, down: bool
) -> None:
    launch(app)
    looks, downloads = Slowly(monkeypatch, "fetch_feed"), Slowly(monkeypatch, "download")
    app.do("update_check")
    assert looks.begun.wait(20)
    assert app.do("update_start")["state"] == "downloading"
    site.down = down
    looks.on.set()
    assert downloads.begun.wait(20)  # the look is over, however it went
    during = app.do("update_status")
    assert (during["state"], during["popup"], during["message"]) == ("downloading", False, None)
    assert app.do("update_start")["state"] == app.do("update_check")["state"] == "downloading"
    site.down = False
    downloads.on.set()
    done = finish(app)
    assert (done["state"], done["message"], downloads.times) == ("ready", None, 1)


@pytest.mark.parametrize("down", [False, True])
def test_stop_reaches_a_download_begun_while_it_looked(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch, down: bool
) -> None:
    launch(app)
    looks, downloads = Slowly(monkeypatch, "fetch_feed"), Slowly(monkeypatch, "download")
    app.do("update_check")
    assert looks.begun.wait(20)
    app.do("update_start")
    site.down = down
    looks.on.set()
    assert downloads.begun.wait(20)
    stopped = app.do("update_stop")
    assert (stopped["state"], stopped["message"]) == ("idle", "Stopped. Nothing was changed.")
    downloads.on.set()
    after = finish(app)
    assert (after["state"], after["staged"], after["message"]) == ("idle", None, "Stopped. Nothing was changed.")
