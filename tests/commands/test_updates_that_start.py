"""A new version goes in only if it starts here (25 Dec, the user: "there shouldn't be a version that doesn't start on a
mac unless the mac itself doesn't have up to date software"). Through the updater's own commands, with a stand-in site
and a downloaded Friday that's a small program: one that needs a later macOS isn't offered, one that doesn't start when
it's tried isn't put in, and Settings → Updates says which and why."""

import os
import plistlib
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from friday.commands import updates
from friday.core import linux_app
from friday.planner.store import kv_get
from friday.sync import trying
from friday.sync import updates as net
from tests.commands.helpers import App, new_app
from tests.commands.test_updates import FEED, IMAGE, Site, finish, launch, version

STARTS, DOESNT, NOT_TRIED = 0, trying.DOESNT_START, trying.NOT_TRIED


class Version:
    """The next version, as it's unpacked: each time it's tried it notes how, and ends as `ends` says in turn."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.ends, self.says, self.waits = folder, [STARTS], "", 0
        self.can_be_tried, self.needs = True, "14.0"
        folder.mkdir()

    def program(self) -> str:
        return f"""#!/bin/sh
        echo "$*|$FRIDAY_DATA_DIR|$FRIDAY_CONFIG|$TMPDIR" >> '{self.folder}/tries'
        ls -d "$TMPDIR" > /dev/null || exit 9
        echo "your week" > "$TMPDIR/copy"
        [ {self.waits} = 0 ] || sleep {self.waits}
        echo '{self.says}' >&2
        ends="{" ".join(map(str, self.ends))}"
        n=$(wc -l < '{self.folder}/tries')
        for each in $ends; do [ "$n" -le 1 ] && break; n=$((n - 1)); done
        [ "$each" = killed ] && kill -9 $$
        exit "$each"
        """

    @property
    def tries(self) -> list[list[str]]:
        noted = self.folder / "tries"
        return [line.split("|") for line in noted.read_text().splitlines()] if noted.exists() else []

    def unpack(self, image: Path, folder: Path) -> Path:
        app = folder / "Friday.app"
        inside = app / "Contents" / "Resources" / "friday" / "python"
        (app / "Contents" / "MacOS").mkdir(parents=True)
        (app / "Contents" / "Info.plist").write_bytes(
            plistlib.dumps({"CFBundleExecutable": "Friday", "LSMinimumSystemVersion": self.needs})
        )
        program = app / "Contents" / "MacOS" / "Friday"
        program.write_text(self.program())
        program.chmod(0o755)
        if self.can_be_tried:
            (inside / trying.TRYOUT).parent.mkdir(parents=True)
            (inside / trying.TRYOUT).write_text("")
        return app


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Site]:
    serving = Site()
    monkeypatch.setattr("urllib.request.urlopen", serving)
    monkeypatch.setenv("FRIDAY_UPDATE_FEED", FEED)
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.1.0")
    monkeypatch.setenv("FRIDAY_UPDATE_DIR", str(tmp_path / "updates"))
    monkeypatch.delenv("FRIDAY_APP_HOST", raising=False)
    updates.RUNS.clear()
    yield serving
    updates.RUNS.clear()


@pytest.fixture
def macos(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    def now(said: str) -> None:
        monkeypatch.setattr(net, "this_macos", lambda: said)

    now("14.6.1")
    return now


@pytest.fixture
def new(site: Site, macos: object, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Version:
    made = Version(tmp_path / "new")
    monkeypatch.setattr(net, "unpack", made.unpack)
    return made


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def update(app: App) -> dict:
    app.do("update_start")
    return finish(app)


def folder(app: App) -> Path:
    return updates.data_file(app.conn).parent


# A later macOS than this Mac has


def test_a_version_for_a_later_macos_isnt_offered_and_settings_says_which(app: App, site: Site, new: Version) -> None:
    site.versions = [version("0.3.0", "Three.") | {"minimum_macos": "15.0"}]
    said = launch(app)
    assert said["versions"] == [] and said["popup"] is False
    assert said["held"] == "Friday 0.3.0 needs a newer macOS"
    assert said["message"].startswith("Friday 0.3.0 needs macOS 15 or later, and this Mac has macOS 14.6.1.")
    assert "Software Update" in said["message"], "what to do about it"


def test_one_that_runs_here_is_still_offered_below_it(app: App, site: Site, new: Version) -> None:
    site.versions[0]["minimum_macos"] = "15.0"
    said = launch(app)
    assert [v["version"] for v in said["versions"]] == ["0.2.0"] and said["popup"] is True
    assert update(app)["staged"].endswith("0.2.0/Friday.app"), "and that's the one Update brings"


@pytest.mark.parametrize(
    "needs, has, offered",
    [("14.0", "14.0", True), ("14.0", "26.6.2", True), ("14.6", "14.6.1", True), ("14.10", "14.9", False),
     ("26", "15.7", False), ("26.0", "26", True), (None, "14.0", True), ("14.0", "", True), ("soon", "14.0", True)],
)  # fmt: skip
def test_macos_versions_are_compared_as_numbers(
    app: App, site: Site, new: Version, macos: Callable[[str], None], needs: str | None, has: str, offered: bool
) -> None:
    """Nothing said, or nothing known of this computer, holds nothing back."""
    site.versions = [version("0.3.0", "Three.") | {"minimum_macos": needs}]
    macos(has)
    assert bool(launch(app)["versions"]) is offered


def test_once_macos_is_updated_its_offered_without_a_look(
    app: App, site: Site, new: Version, macos: Callable[[str], None]
) -> None:
    site.versions = [version("0.3.0", "Three.") | {"minimum_macos": "15.0"}]
    launch(app)
    macos("15.1")
    said = app.do("update_status")
    assert [v["version"] for v in said["versions"]] == ["0.3.0"] and said["held"] is said["message"] is None


def test_an_app_that_needs_more_than_the_site_said_isnt_put_in(app: App, site: Site, new: Version) -> None:
    """The app itself knows best: the site's number was once written by hand."""
    site.versions = [version("0.3.0", "Three.")]
    new.needs = "15.0"
    launch(app)
    said = update(app)
    assert said["staged"] is None and said["versions"] == [] and new.tries == []
    assert said["held"] == "Friday 0.3.0 needs a newer macOS"
    assert not (updates.staging_folder() / "0.3.0").exists()


def test_friday_for_linux_goes_by_no_macos(app: App, site: Site, new: Version, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRIDAY_APP_HOST", "linux")
    assert net.runs_here({"minimum_macos": "99.0"})


# Tried before it goes in


def test_a_version_is_tried_on_your_data_before_its_ready(app: App, site: Site, new: Version) -> None:
    launch(app)
    said = update(app)
    assert said["state"] == "ready" and said["staged"].endswith("0.3.0/Friday.app") and said["held"] is None
    ((how, data, config, copies),) = new.tries
    assert how == "--try" and data == str(folder(app)) and config == os.environ["FRIDAY_CONFIG"]
    assert Path(copies).is_relative_to(updates.staging_folder()) and not Path(copies).exists(), "no copy of yours stays"


def test_while_its_tried_the_page_is_told(app: App, site: Site, new: Version) -> None:
    new.waits = 1
    launch(app)
    app.do("update_start")
    seen = set()
    thread = updates.run_for(app.conn).thread
    assert thread is not None
    while thread.is_alive():
        said = app.do("update_status")
        seen.add((said["state"], said["trying"]))
        thread.join(0.05)
    assert ("downloading", True) in seen
    assert app.do("update_status")["trying"] is False


@pytest.mark.parametrize("ends", [DOESNT, "killed", 5])
def test_one_that_doesnt_start_isnt_put_in_and_settings_says_so(
    app: App, site: Site, new: Version, ends: int | str
) -> None:
    site.versions = [version("0.3.0", "Three.")]
    new.ends, new.says = [ends], "friday: no such column: due_day"
    launch(app)
    said = update(app)
    assert said["state"] == "idle" and said["staged"] is None and said["versions"] == [] and said["popup"] is False
    assert said["held"] == "Friday 0.3.0 doesn't start on this Mac"
    assert said["message"] == (
        "Friday 0.3.0 was tried on a copy of your data and didn't start on this Mac, so it wasn't put in. You still "
        "have Friday 0.1.0, and nothing of yours changed. Friday will offer you the next version instead."
    )
    assert len(new.tries) == 2, "once more, in case the Mac was only busy"
    assert not (updates.staging_folder() / "0.3.0").exists(), "nothing to put in by mistake"


def test_one_that_starts_the_second_time_goes_in(app: App, site: Site, new: Version) -> None:
    new.ends = [DOESNT, STARTS]
    launch(app)
    assert update(app)["state"] == "ready"


def test_it_isnt_offered_again_after_a_look_or_a_restart_but_the_next_one_is(
    app: App, site: Site, new: Version
) -> None:
    site.versions = [version("0.3.0", "Three.")]
    new.ends = [DOESNT]
    launch(app)
    update(app)
    again = launch(app)
    assert again["versions"] == [] and again["held"] == "Friday 0.3.0 doesn't start on this Mac"
    site.versions.insert(0, version("0.4.0", "Four."))
    new.ends = [DOESNT, DOESNT, STARTS]
    after = launch(app)
    assert [v["version"] for v in after["versions"]] == ["0.4.0"] and after["popup"] is True
    assert update(app)["state"] == "ready"


def test_the_one_before_it_that_starts_is_offered_instead(app: App, site: Site, new: Version) -> None:
    new.ends = [DOESNT, DOESNT, STARTS]
    launch(app)
    said = update(app)
    assert [v["version"] for v in said["versions"]] == ["0.2.0"]
    assert update(app)["staged"].endswith("0.2.0/Friday.app")


def test_a_new_macos_is_another_chance(app: App, site: Site, new: Version, macos: Callable[[str], None]) -> None:
    site.versions = [version("0.3.0", "Three.")]
    new.ends = [DOESNT]
    launch(app)
    update(app)
    macos("15.0")
    said = app.do("update_status")
    assert [v["version"] for v in said["versions"]] == ["0.3.0"] and said["held"] is None


def test_the_words_go_once_you_have_it_or_a_later_one(
    app: App, site: Site, new: Version, monkeypatch: pytest.MonkeyPatch
) -> None:
    site.versions = [version("0.3.0", "Three.")]
    new.ends = [DOESNT]
    launch(app)
    update(app)
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.3.0")  # put in by hand, from the site
    said = launch(app)
    assert said["held"] is None and said["message"] is None


def test_one_that_couldnt_be_tried_says_nothing_of_the_version(app: App, site: Site, new: Version) -> None:
    """No room for the copy, say: it's offered as before, and Update tries again."""
    new.ends, new.says = [NOT_TRIED], "friday: your data could not be copied: disk I/O error"
    launch(app)
    said = update(app)
    assert said["state"] == "failed" and said["staged"] is None and said["held"] is None
    assert said["message"] == "The new version couldn't be tried on this Mac just now; press Update to try again."
    assert said["versions"][0]["version"] == "0.3.0" and said["popup"] is True
    assert len(new.tries) == 1
    new.ends = [NOT_TRIED, STARTS]
    assert update(app)["state"] == "ready"


def test_a_disk_too_full_to_try_it_is_said_as_that(app: App, site: Site, new: Version) -> None:
    new.ends, new.says = [NOT_TRIED], "friday: [Errno 28] No space left on device"
    launch(app)
    assert update(app)["message"].startswith("This computer's disk is full; free some space")


def test_one_that_never_ends_is_ended(app: App, site: Site, new: Version, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(trying, "WITHIN_S", 0.5)
    new.waits = 30
    launch(app)
    said = update(app)
    assert said["state"] == "failed" and said["message"].startswith("The new version couldn't be tried")


def test_stop_while_its_tried_is_at_once_and_leaves_nothing(app: App, site: Site, new: Version) -> None:
    new.waits = 30
    launch(app)
    app.do("update_start")
    until = threading.Event()
    for _ in range(200):
        if new.tries:
            break
        until.wait(0.05)
    assert app.do("update_stop")["message"] == "Stopped. Nothing was changed."
    said = finish(app)
    assert said["state"] == "idle" and said["staged"] is None and said["held"] is None, "not its fault"
    assert not (updates.staging_folder() / "0.3.0").exists()


def test_a_version_from_before_this_goes_in_untried(app: App, site: Site, new: Version) -> None:
    """Leaving test users can offer an older one: opened with --try it would open its window."""
    new.can_be_tried = False
    launch(app)
    assert update(app)["state"] == "ready" and new.tries == []


def test_friday_for_linux_tries_its_own_the_same_way(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The program inside it, as Linux/run.sh starts it."""
    monkeypatch.setenv("FRIDAY_APP_HOST", "linux")
    staged = tmp_path / "friday-0.9.4.1"
    python = staged / "friday" / "python"
    assert trying.how(staged) is None
    (python / trying.TRYOUT).parent.mkdir(parents=True)
    (python / trying.TRYOUT).write_text("")
    assert trying.how(staged) == [str(python / "bin" / "python3.12"), "-P", "-m", "friday.server.main", "try"]


# One the Mac put back after it went in (Mac/Sources/Comeback.swift)


def test_a_version_the_mac_put_back_is_said_and_not_offered(app: App, site: Site, new: Version) -> None:
    site.versions = [version("0.3.0", "Three.")]
    updates.staging_folder().mkdir(parents=True)
    (updates.staging_folder() / "put-back").write_text("0.3.0\n")
    said = launch(app)
    assert said["versions"] == [] and said["held"] == "Friday 0.3.0 didn't start on this Mac"
    assert said["message"].startswith("Friday 0.3.0 didn't start on this Mac, so Friday 0.1.0 is back.")
    site.versions.insert(0, version("0.4.0", "Four."))
    assert [v["version"] for v in launch(app)["versions"]] == ["0.4.0"]


@pytest.mark.parametrize("left", ["", "rubbish", "0.1.0", "0.0.9"])
def test_a_note_that_says_nothing_or_of_a_version_you_have_is_passed_over(
    app: App, site: Site, new: Version, left: str
) -> None:
    updates.staging_folder().mkdir(parents=True)
    (updates.staging_folder() / "put-back").write_text(left)
    said = launch(app)
    assert said["held"] is None and said["message"] is None


def test_what_was_tried_is_kept_with_your_data(app: App, site: Site, new: Version) -> None:
    new.ends = [DOESNT]
    launch(app)
    update(app)
    assert kv_get(app.conn, "update_refused", None, 1) == {"version": "0.3.0", "system": "14.6.1"}
    assert IMAGE and linux_app.put_back() is None
