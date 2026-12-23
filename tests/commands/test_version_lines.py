"""Two lines of versions, numbered apart (16 Dec, the owner: "the test users can be on 0.8.12.1 and the public can be on
0.8.2.0", and neither sees the last number): everyone's versions end in .0, test users' in .1, and the first three
numbers of the two lines don't line up. Black box through the updater's commands: each line is offered only its own
versions; leaving test users offers everyone's current version whatever its number; what changed is told on your own
line; a version is shown as "0.8.0" and a test users' one as "0.9.0 (test)". The site is the test-user stand-in."""

from collections.abc import Iterator

import pytest

from friday.commands import updates
from tests.commands.helpers import App, new_app
from tests.commands.test_test_users import Site, join
from tests.commands.test_test_users import site as test_users_site  # noqa: F401  (the fixture, by its own name)
from tests.commands.test_updates import finish, launch, version


def lines(site: Site) -> None:
    """Everyone on 0.8.2.0 (after 0.8.0.0 and 0.8.1.0), test users on 0.8.12.1: their numbers don't line up."""
    site.everyone = [version("0.8.2.0", "Two, for everyone."), version("0.8.1.0", "One, for everyone."),
                     version("0.8.0.0", "Nought, for everyone.")]  # fmt: skip
    site.test = version("0.8.12.1", "Twelve, for test users.") | {
        "url": "https://site.example/test/Friday-0.8.12.1.dmg", "test": True}  # fmt: skip


@pytest.fixture
def site(test_users_site: Site) -> Iterator[Site]:  # noqa: F811
    lines(test_users_site)
    yield test_users_site


@pytest.fixture
def app(tmp_path) -> App:  # noqa: ANN001
    return new_app(tmp_path)


def offered(status: dict) -> list[str]:
    return [v["version"] for v in status["versions"]]


def test_everyone_is_offered_only_everyones_versions(app: App, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.8.0.0")
    status = launch(app)
    assert offered(status) == ["0.8.2.0", "0.8.1.0"]
    assert status["have_shown"] == "0.8.0"
    assert [v["shown"] for v in status["versions"]] == ["0.8.2", "0.8.1"]


def test_a_test_user_is_offered_only_test_users_versions_even_when_everyones_number_is_higher(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.8.5.1")
    join(app)
    site.everyone.insert(0, version("0.9.0.0", "Nine, for everyone."))  # above the test users' number: not theirs
    status = launch(app)
    assert offered(status) == ["0.8.12.1"]
    assert status["have_shown"] == "0.8.5 (test)"
    assert status["versions"][0]["shown"] == "0.8.12 (test)" and status["versions"][0]["test"] is True


def test_up_to_date_on_the_test_line_while_everyone_has_a_higher_number(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.8.12.1")
    join(app)
    site.everyone.insert(0, version("0.9.0.0", "Nine, for everyone."))
    status = launch(app)
    assert offered(status) == [] and status["popup"] is False


def test_leaving_test_users_offers_everyones_current_version_whatever_its_number(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.8.12.1")  # test users' number, above everyone's 0.8.2.0
    join(app)
    launch(app)
    app.do("update_test_leave")
    status = finish(app)
    assert offered(status) == ["0.8.2.0"]  # lower, but everyone's newest: back on everyone's line
    assert offered(launch(app)) == ["0.8.2.0"]  # and still on the next look
    assert status["versions"][0]["shown"] == "0.8.2"


def test_removed_in_the_hub_a_test_version_is_offered_everyones_current(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.8.12.1")
    join(app)
    launch(app)
    site.codes.clear()  # the hub forgot the code: everyone's feed, saying nobody
    assert offered(launch(app)) == ["0.8.2.0"]


def test_what_changed_is_told_from_your_own_line_only(app: App, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.8.5.1")
    join(app)
    site.test = site.test | {"version": "0.8.12.1"}
    launch(app)  # 0.8.5.1 reads the feed: both lines' notes are kept
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.8.12.1")
    after = launch(app)
    assert [v["version"] for v in after["whats_new"]] == ["0.8.12.1"]  # never everyone's 0.8.x.0 in between
    assert after["whats_new"][0]["shown"] == "0.8.12 (test)"


def test_from_an_old_three_part_version_the_first_of_a_line_is_offered(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fridays from before the lines (0.6.18 for everyone, 0.7.12 for test users) go on to their line's first."""
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.6.18")
    assert offered(launch(app)) == ["0.8.2.0", "0.8.1.0", "0.8.0.0"]
    assert launch(app)["have_shown"] == "0.6.18"


def test_a_test_user_on_an_old_three_part_version_is_offered_the_test_line(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.7.12")
    join(app)
    assert offered(launch(app)) == ["0.8.12.1"]


def test_a_version_shown_never_has_its_line_number(app: App, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    for number, shown in [("0.8.0.0", "0.8.0"), ("0.10.3.0", "0.10.3"), ("0.9.0.1", "0.9.0 (test)"),
                          ("0.6.18", "0.6.18")]:  # fmt: skip
        monkeypatch.setenv("FRIDAY_APP_VERSION", number)
        updates.RUNS.clear()
        assert app.do("update_status")["have_shown"] == shown


def test_leaving_with_settings_everyones_version_cant_open_offers_nothing_yet(
    app: App, site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    """23 Dec, the audit: a shortcut changed in a test version, then everyone's 0.8.2.0 stopped while starting, for
    good. It's offered once everyone's version is one that opens the data."""
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.8.12.1")
    app.do("settings_set", key="shortcuts", value={"keys": {"add": "q"}})
    assert offered(launch(app)) == []
    site.everyone.insert(0, version("0.8.3.0", "Three, for everyone."))
    assert offered(launch(app)) == ["0.8.3.0"]
