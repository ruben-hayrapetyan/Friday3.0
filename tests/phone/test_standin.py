"""The stand-in for iCloud keeps records as CloudKit's zone does, as far as the phone link uses it (9 Dec, C145): the
contract the Mac's link and the iPhone app are written against, and that Mac/Tests checks of the Swift store too, so a
store that passes here behaves like the one the real iCloud will be. Directly, and over HTTP as the Swift side asks."""

import pytest
from starlette.testclient import TestClient

from tests.phone.standin import Zone, app


@pytest.fixture
def zone() -> Zone:
    return Zone()


def test_a_new_zone_has_nothing_and_token_0(zone: Zone) -> None:
    assert zone.changes(0) == {"records": [], "deleted": [], "token": 0}


def test_saving_replaces_a_record_whole_and_moves_its_change_on(zone: Zone) -> None:
    first = zone.save("Snapshot", "mac-1", {"generation": 1, "made": "9am"})
    second = zone.save("Snapshot", "mac-1", {"generation": 2})
    assert (first["change"], second["change"]) == (1, 2)
    [now] = zone.changes(0)["records"]
    assert now["fields"] == {"generation": 2} and now["change"] == 2  # "made" went: saved whole


def test_changes_since_a_token_are_only_what_came_after_it_oldest_first(zone: Zone) -> None:
    zone.save("Command", "c1", {"name": "add"})
    token = zone.changes(0)["token"]
    zone.save("Command", "c2", {"name": "done"})
    zone.save("Command", "c3", {"name": "start"})
    later = zone.changes(token)
    assert [r["name"] for r in later["records"]] == ["c2", "c3"] and later["token"] == 3
    assert zone.changes(later["token"]) == {"records": [], "deleted": [], "token": 3}


def test_a_record_changed_twice_comes_once_as_it_is_now(zone: Zone) -> None:
    zone.save("Snapshot", "mac-1", {"generation": 1})
    zone.save("Snapshot", "mac-1", {"generation": 2})
    assert [r["fields"] for r in zone.changes(0)["records"]] == [{"generation": 2}]


def test_deleting_leaves_a_mark_after_the_token_and_saving_again_takes_it_away(zone: Zone) -> None:
    zone.save("Command", "c1", {})
    token = zone.changes(0)["token"]
    assert zone.delete("c1") is True
    assert zone.changes(token) == {"records": [], "deleted": ["c1"], "token": 2}
    assert zone.changes(0)["records"] == []
    zone.save("Command", "c1", {"again": True})
    assert zone.changes(token)["deleted"] == [] and zone.changes(token)["records"][0]["fields"] == {"again": True}


def test_deleting_what_isnt_there_says_so_and_changes_nothing(zone: Zone) -> None:
    assert zone.delete("nothing") is False
    assert zone.changes(0)["token"] == 0


def test_a_record_needs_a_type_and_a_name(zone: Zone) -> None:
    with pytest.raises(ValueError):
        zone.save("", "x", {})
    with pytest.raises(ValueError):
        zone.save("Command", "", {})


def test_saving_keeps_a_copy_not_the_callers_dict(zone: Zone) -> None:
    fields = {"name": "add"}
    zone.save("Command", "c1", fields)
    fields["name"] = "drop"
    assert zone.changes(0)["records"][0]["fields"] == {"name": "add"}


# over HTTP, as the Swift store and the simulator ask


def test_over_http_save_changes_and_delete() -> None:
    client = TestClient(app())
    saved = client.post("/records", json={"type": "Command", "name": "phone/c1", "fields": {"name": "add"}})
    assert saved.status_code == 200 and saved.json()["change"] == 1
    assert client.get("/changes", params={"since": 0}).json()["records"][0]["name"] == "phone/c1"
    assert client.delete("/records/phone/c1").status_code == 200  # a name with a slash in it
    assert client.get("/changes", params={"since": 1}).json() == {"records": [], "deleted": ["phone/c1"], "token": 2}
    assert client.delete("/records/phone/c1").status_code == 404


def test_over_http_what_isnt_right_is_refused() -> None:
    client = TestClient(app())
    assert client.post("/records", json={"type": "Command"}).status_code == 400
    assert client.get("/changes", params={"since": "soon"}).status_code == 400


def test_held_a_phones_command_waits_and_nothing_is_lost() -> None:
    """For screen tests: while held, the changes stop just before the first command, and the token doesn't pass it."""
    zone = Zone()
    zone.save("Snapshot", "snapshot/mac", {"made": "9:00"})
    zone.hold(True)
    zone.save("Command", "command/a", {"name": "add"})
    zone.save("Snapshot", "snapshot/mac", {"made": "9:01"})  # after it: waits too, in order
    seen = zone.changes(0)
    assert seen["records"] == [] and seen["token"] == 1  # the 9:00 one, change 1, was replaced at change 3: it waits
    zone.hold(False)
    seen = zone.changes(seen["token"])
    assert [r["name"] for r in seen["records"]] == ["command/a", "snapshot/mac"] and seen["token"] == 3


def test_held_what_came_before_the_command_still_comes() -> None:
    zone = Zone()
    zone.save("Result", "result/x", {"ok": "true"})
    zone.hold(True)
    zone.save("Command", "command/a", {"name": "add"})
    assert [r["name"] for r in zone.changes(0)["records"]] == ["result/x"] and zone.changes(0)["token"] == 1
    zone.hold(False)
    assert [r["name"] for r in zone.changes(1)["records"]] == ["command/a"]


def test_hold_over_http() -> None:
    client = TestClient(app())
    assert client.post("/hold", json={"on": True}).json() == {"held": True}
    client.post("/records", json={"type": "Command", "name": "command/a", "fields": {}})
    assert client.get("/changes", params={"since": 0}).json()["records"] == []
    client.post("/hold", json={"on": False})
    assert [r["name"] for r in client.get("/changes", params={"since": 0}).json()["records"]] == ["command/a"]


def test_it_says_how_often_the_phone_has_read_never_the_macs_link() -> None:
    """So a screen test knows the app it opened is reading here (23 Dec: the first one after the simulator starts can
    come up without the test's settings, looking in the real iCloud for its whole minute)."""
    with TestClient(app()) as phone:
        assert phone.get("/heard").json() == {"phone": 0}
        phone.get("/changes?since=0", headers={"user-agent": "phonelink (unknown version) CFNetwork/3860 Darwin/25.6"})
        phone.get("/changes?since=0", headers={"user-agent": "python-httpx/0.28"})
        assert phone.get("/heard").json() == {"phone": 0}, "the Mac's link and the tests' own looks aren't the phone"
        phone.get("/changes?since=0", headers={"user-agent": "Friday/9 CFNetwork/3860 Darwin/25.6"})
        phone.get("/changes?since=4", headers={"user-agent": "Friday/9 CFNetwork/3860 Darwin/25.6"})
        assert phone.get("/heard").json() == {"phone": 2}
        phone.post("/hold", json={"on": True})
        phone.get("/changes?since=4", headers={"user-agent": "Friday/9 CFNetwork/3860 Darwin/25.6"})
        assert phone.get("/heard").json() == {"phone": 3}, "with the changes held, too"
