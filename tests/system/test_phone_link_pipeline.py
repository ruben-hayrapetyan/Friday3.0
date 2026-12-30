"""Friday on your iPhone, the Mac's side, the whole pipeline (C94, C143–C145, 9 Dec): a real `fridayd serve`, its
worker planning each change, asked over HTTP as the Mac app's link asks it: the snapshot the phone shows, and the
phone's changes sent as the link sends them (X-Friday-Client: phone, an Idempotency-Key each), what isn't the phone's
refused in words, each change made once however often it's sent, and in the next snapshot."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.system.test_beat_plan_system import TZ, Friday

PHONE = {"x-friday-client": "phone"}


@pytest.fixture(scope="module")
def friday(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Friday]:
    server = Friday(tmp_path_factory.mktemp("phone-link"))
    yield server
    server.stop()


def planned(friday: Friday) -> dict:
    """The snapshot once the worker's plan has caught up with every change so far."""
    friday.until(lambda: (s := friday.q("status"))["plan_generation"] is not None
                 and s["plan_generation"] >= s["generation"])  # fmt: skip
    return friday.q("phone_snapshot")


def send(friday: Friday, verb: str, once: str, /, **body: object) -> object:
    """As the Mac app's link sends a change made on the phone, `once` its id (the Idempotency-Key)."""
    return friday.http.post(f"/api/c/{verb}", json=body, headers=PHONE | {"idempotency-key": once})


def tomorrow(hhmm: str) -> str:
    return (datetime.now(ZoneInfo(TZ)) + timedelta(days=1)).strftime(f"%Y-%m-%dT{hhmm}")


def test_the_snapshot_is_what_the_macs_pages_say(friday: Friday) -> None:
    friday.c("add", title="Essay", duration_min=120, due=tomorrow("23:00"))
    said = planned(friday)
    assert said["version"] == 1 and said["timezone"] == TZ
    assert said["todos"] == friday.q("items")
    assert said["decisions"] == friday.q("status")["decisions"] and said["badge"] == len(said["decisions"])
    assert said["plan"]["generation"] == said["generation"]
    assert "Essay" in {b["title"] for b in said["plan"]["blocks"]}


def test_a_change_from_the_phone_is_made_once_and_shows_in_the_next_snapshot(friday: Friday) -> None:
    first = send(friday, "add", "phone-add-1", text="Call the bank ~15m")
    again = send(friday, "add", "phone-add-1", text="Call the bank ~15m")
    assert first.status_code == again.status_code == 200
    assert again.json()["repeated"] and again.json()["command_id"] == first.json()["command_id"]
    said = planned(friday)
    assert [t["title"] for t in said["todos"]].count("Call the bank") == 1


def test_what_isnt_the_phones_is_refused_in_words(friday: Friday) -> None:
    answer = send(friday, "settings_set", "phone-settings-1", key="llm", value={"provider": "ollama"})
    assert answer.status_code == 422
    assert "That's done in Friday on your Mac, not on your phone" in answer.text
    assert friday.q("settings")["clock"] == "12h"


def test_the_phone_times_marks_done_and_undoes_its_own(friday: Friday) -> None:
    bank = next(t["id"] for t in friday.q("items") if t["title"] == "Call the bank")
    assert send(friday, "start", "phone-start-1", id=bank).status_code == 200
    assert planned(friday)["timer"]["item_id"] == bank
    assert send(friday, "stop", "phone-stop-1").status_code == 200
    done = send(friday, "done", "phone-done-1", id=bank)
    assert done.status_code == 200
    assert bank not in {t["id"] for t in planned(friday)["todos"]}
    undo = send(friday, "undo", "phone-undo-1", command_id=done.json()["command_id"])
    assert undo.status_code == 200
    assert bank in {t["id"] for t in planned(friday)["todos"]}


def test_the_phone_cant_undo_yours(friday: Friday) -> None:
    friday.c("add", title="Yours from the Mac", duration_min=30)
    yours = friday.http.post("/api/c/add", json={"title": "Also yours", "duration_min": 30}).json()["command_id"]
    answer = send(friday, "undo", "phone-undo-2", command_id=yours)
    assert answer.status_code == 422 and "only what it did" in answer.text
