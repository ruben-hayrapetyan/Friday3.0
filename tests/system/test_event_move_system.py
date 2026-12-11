"""An event's calendar changed over HTTP, as the Mac's event editor and the phone change it (11 Dec, the user: "there is
no way to easily change the clanedar of an event in friday"): a real fridayd takes `event_calendar`, shows the event in
its new calendar at once, and hands the Mac app the job of making it there."""

import pytest

from tests.system.test_beat_plan_system import Friday

HOME = {"id": "home", "name": "Home", "account": "iCloud", "type": "caldav", "color": "#3a5a8c", "writable": True}


@pytest.fixture(scope="module")
def friday(tmp_path_factory: pytest.TempPathFactory) -> Friday:
    server = Friday(tmp_path_factory.mktemp("event-move"))
    yield server
    server.stop()


def test_an_event_kept_only_in_friday_moves_onto_a_calendar_and_back(friday: Friday) -> None:
    friday.c(
        "mac_sync", calendars=[HOME], events=[], since="2026-01-01T00:00:00-05:00", until="2027-12-31T00:00:00-05:00"
    )
    made = friday.c("add", title="Moving day", when="fixed", start="2027-01-05T10:00", end="2027-01-05T11:00",
                    calendar="")["item"]  # fmt: skip
    assert friday.c("event_calendar", id=made["id"], calendar="home")["message"] == "Moved to Home"
    assert friday.q("item", id=made["id"])["item"]["calendar"] == "Home"  # at once
    jobs = [j for j in friday.q("mac_writes") if j["op"] == "create" and j["title"] == "Moving day"]
    assert [j["calendar"] for j in jobs] == ["home"]  # the Mac app makes it there
    assert friday.c("event_calendar", id=made["id"], calendar="")["message"] == "Kept only in Friday"
    assert friday.q("item", id=made["id"])["item"]["calendar"] is None
    assert not [j for j in friday.q("mac_writes") if j["title"] == "Moving day"]  # not made after all
    with pytest.raises(AssertionError, match="Friday can't save to that calendar"):
        friday.c("event_calendar", id=made["id"], calendar="nowhere")
