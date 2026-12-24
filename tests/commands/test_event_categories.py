"""An event's category and who said (31 Oct: categories by word lists were "a very fragile way to do this"; clues
instead, Claude asked only within the call Friday already makes, and your choice before all)."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from friday.commands.rating import rate_upcoming
from friday.core.items import FieldError
from friday.planner.store import kv_get, kv_set
from tests.commands.helpers import App, new_app
from tests.ingest.test_rating import Answering

CATEGORIES = {
    "categories": [
        {"name": "Classes", "slug": "class", "color": "blue", "pattern": r"\blecture\b"},
        {"name": "Club meetings", "slug": "club", "color": "orange", "pattern": ""},
        {"name": "Social", "slug": "social", "color": "pink", "pattern": "poker"},
        {"name": "Professional", "slug": "professional", "color": "purple", "pattern": ""},
    ]
}


@pytest.fixture
def app(tmp_path: Path) -> App:
    made = new_app(tmp_path)
    made.do("settings_set", key="categories", value=CATEGORIES)
    return made


def event(app: App, title: str, day: int = 20, at: str = "18:00") -> int:
    start = f"2026-10-{day}T{at}"
    end = f"2026-10-{day}T{int(at[:2]) + 1:02d}{at[2:]}"
    return int(app.do("add", title=title, when="fixed", start=start, end=end)["item"]["id"])


def facts(app: App, item_id: int) -> tuple[str | None, str | None]:
    item = app.do("item", id=item_id)["item"]
    return item["category"], item["category_by"]


def claude_said(app: App, said: dict[str, str]) -> None:
    ratings = {title.lower(): {"level": "optional", "reason": "x", "category": c} for title, c in said.items()}
    app.conn.execute(
        "INSERT OR REPLACE INTO kv (user_id, key, value) VALUES (1, 'event_ratings', ?)", [json.dumps(ratings)]
    )


def test_your_words_then_claude_and_each_says_who(app: App) -> None:
    lecture, poker, chess = event(app, "CS 2112 Lecture"), event(app, "Poker night", 21), event(app, "Chess Club", 22)
    claude_said(app, {"Chess Club": "Club meetings"})
    assert facts(app, lecture) == ("Classes", "always")
    assert facts(app, poker) == ("Social", "always")
    assert facts(app, chess) == ("Club meetings", "claude")


def test_an_empty_word_list_finds_nothing(app: App) -> None:
    dentist = event(app, "Dentist")
    assert facts(app, dentist) == (None, None)


def test_your_choice_comes_first_for_every_event_with_its_title_and_can_be_undone(app: App) -> None:
    first, second = event(app, "Poker night", 20), event(app, "Poker night", 27)
    chose = app.full("event_category", payload={"id": first, "category": "Club meetings"})
    assert chose.result["message"] == "Poker night is Club meetings now, and events like it follow"
    assert facts(app, first) == facts(app, second) == ("Club meetings", "you")
    app.do("undo", command_id=chose.command_id)
    assert facts(app, second) == ("Social", "always")


def test_none_and_back_to_friday(app: App) -> None:
    poker = event(app, "Poker night")
    app.do("event_category", id=poker, category="")
    assert facts(app, poker) == (None, "you")
    app.do("event_category", id=poker, category=None)
    assert facts(app, poker) == ("Social", "always")


def test_what_you_choose_spreads_to_events_like_it_before_claude(app: App) -> None:
    for day, title in ((20, "Chess Club"), (21, "Poker night"), (22, "Jane Street info session"), (23, "Math lecture")):
        event(app, title, day)
    gbody = event(app, "CATC GBody", 24)
    mandatory = event(app, "[CATC - Mandatory] GBody", 25)
    claude_said(app, {"Chess Club": "Club meetings", "Jane Street info session": "Professional",
                      "CATC GBody": "Social", "[CATC - Mandatory] GBody": "Social"})  # fmt: skip
    assert facts(app, mandatory) == ("Social", "claude")
    app.do("event_category", id=gbody, category="Club meetings")
    assert facts(app, mandatory) == ("Club meetings", "similar")
    assert app.do("item", id=mandatory)["item"]["category_like"] == "CATC GBody"


def test_an_event_much_like_one_claude_placed_takes_its_category_as_similar(app: App) -> None:
    names = ("Jane Street info session", "Citadel info session", "Optiver info session", "IMC info session")
    for day, title in enumerate(names, start=20):
        event(app, title, day)
    claude_said(app, dict.fromkeys(names, "Professional"))
    virtual = event(app, "Citadel info session (virtual)", 26)
    assert facts(app, virtual) == ("Professional", "similar")
    assert app.do("item", id=virtual)["item"]["category_like"] == "Citadel info session"


def test_an_unsure_guess_is_offered_not_painted(app: App) -> None:
    event(app, "Jane Street info session", 20)
    event(app, "Citadel info session", 21)
    claude_said(app, {"Jane Street info session": "Professional", "Citadel info session": "Professional"})
    talk = event(app, "Info night", 22)
    item = app.do("item", id=talk)["item"]
    assert item["category"] is None and item["category_color"] is None
    assert item["category_hint"] == "Professional"


def test_choosing_checks_the_event_and_the_category(app: App) -> None:
    poker = event(app, "Poker night")
    task = app.do("add", title="Essay", due="2026-10-22T17:00", duration_min=60)["item"]["id"]
    with pytest.raises(FieldError):
        app.do("event_category", id=poker, category="Sports")
    with pytest.raises(FieldError):
        app.do("event_category", id=task, category="Social")


def test_a_merge_takes_your_choices_along(app: App) -> None:
    chess = event(app, "Chess Club")
    app.do("event_category", id=chess, category="Club meetings")
    app.do("category_merge", name="Club meetings", into="Social")
    assert facts(app, chess) == ("Social", "you")


def test_a_category_deleted_since_claude_chose_it_is_asked_about_again(app: App) -> None:
    event(app, "Chess Club")
    claude_said(app, {"Chess Club": "Chess"})
    answer = {"events": [{"title": "Chess Club", "level": "likely", "reason": "a club", "category": "Club meetings"}]}
    assert rate_upcoming(app.conn, app.now_utc, client=Answering(json.dumps(answer))) == 1


def test_claude_is_told_what_friday_knows_and_what_each_category_has_meant(app: App) -> None:
    for day, title in ((20, "CUAI meeting"), (21, "CUAI zoom")):
        event(app, title, day)
    claude_said(app, {"CUAI meeting": "Club meetings", "CUAI zoom": "Club meetings"})
    new = event(app, "CUAI subteam meeting", 22)
    app.conn.execute("UPDATE items SET location = 'Gates 114' WHERE id = ?", [new])
    ai = Answering(json.dumps({"events": [{"title": "CUAI subteam meeting", "level": "likely", "reason": "club",
                                            "category": "Club meetings"}]}))  # fmt: skip
    assert rate_upcoming(app.conn, app.now_utc, client=ai) == 1
    request = ai.asked[0]
    text = request["messages"][0]["content"][0]["text"]
    assert '- CUAI subteam meeting\n    place: Gates 114; like "CUAI meeting" (Club meetings)' in text
    assert "Club meetings: CUAI meeting, CUAI zoom" in text
    assert "CUAI" not in request["system"]  # a command's arguments, which every account on the computer can see
    ratings = json.loads(app.conn.execute("SELECT value FROM kv WHERE key = 'event_ratings'").fetchone()[0])
    assert ratings["cuai subteam meeting"]["category"] == "Club meetings"  # its title, without what was told


def test_others_room_bookings_wear_their_calendars_color_not_a_guess(app: App) -> None:
    # 31 Oct: Library Rooms' "Rohan: Olin 603" came out Social, Claude going by the friend's name.
    from friday.commands.fetching import sync

    rooms = {"id": "rooms", "name": "Library Rooms", "account": "Google", "type": "caldav", "color": "#8a4cb5"}
    booking = {"id": "b1", "calendar": "rooms", "title": "Rohan: Olin 603",
               "start": "2026-10-20T17:00:00-04:00", "end": "2026-10-20T19:00:00-04:00"}  # fmt: skip
    app.do("mac_sync", calendars=[rooms], events=[booking], since="2026-10-18T00:00:00-04:00",
           until="2026-12-14T00:00:00-05:00")  # fmt: skip
    sync(app.conn, app.now_utc)
    (item_id,) = [i["id"] for i in app.table("items") if i["title"] == "Rohan: Olin 603"]
    claude_said(app, {"Rohan: Olin 603": "Social"})
    shown = app.do("item", id=item_id)["item"]
    assert (shown["category"], shown["category_by"], shown["left_out"]) == (None, None, "calendar")
    assert shown["calendar_color"] == "violet"
    app.do("event_category", id=item_id, category="Club meetings")  # yours still goes
    assert facts(app, item_id) == ("Club meetings", "you")


def test_friday_s_past_plan_can_be_left_off_the_calendar_and_the_first_name_still_reads(app: App) -> None:
    # 2 Nov: "i want it to show when i worked i just don't want it to show its own schedule"; for a day the switch was
    # saved as show_missed.
    look = app.do("settings")["calendar_look"]
    assert look["show_past_plan"] is True
    app.do("settings_set", key="calendar_look", value={**look, "show_past_plan": False})
    assert app.do("settings")["calendar_look"]["show_past_plan"] is False
    old = {k: v for k, v in look.items() if k != "show_past_plan"} | {"show_missed": False}
    app.conn.execute("UPDATE settings SET value = ? WHERE key = 'calendar_look'", [json.dumps(old)])
    assert app.do("settings")["calendar_look"]["show_past_plan"] is False


@pytest.mark.parametrize(
    ("title", "category", "color"),
    [("Gym", "Exercise", "orange"), ("MATH 1920 Prelim 2", "Exam", "red"), ("CS 2110 Lecture", "Class", "sapgreen"),
     ("Dentist appointment", "Meeting", "blue"), ("Flight to NYC", "Travel", "violet"),
     ("Mom's birthday", "Social", "pink"), ("Shift at the library", "Work", "purple")],
)  # fmt: skip
def test_a_new_install_paints_events_with_the_starter_set(
    tmp_path: Path, title: str, category: str, color: str
) -> None:
    """8 Nov, from users: "no default categories so all of their events just get added as gray"."""
    app = new_app(tmp_path)
    item = app.do("item", id=event(app, title))["item"]
    assert (item["category"], item["category_color"], item["category_by"]) == (category, color, "always")


# 23 Dec, the audit: a category merged into another while the AI was rating new events came undone: the ratings read
# before it answered were written over the merge, back in a category that's gone.
class Meanwhile(Answering):
    """An AI you do something during the answer of."""

    def __init__(self, answer: dict, do: Callable[[], object]) -> None:
        super().__init__(json.dumps(answer))
        self.do = do

    def create(self, **request: object) -> object:
        self.do()
        return super().create(**request)


def test_a_merge_made_while_the_ai_answers_stands(app: App) -> None:
    old = event(app, "Zorb gala")
    claude_said(app, {"Zorb gala": "Club meetings"})
    event(app, "Chess Club", 21)
    said = {"events": [{"title": "Chess Club", "level": "likely", "reason": "a club", "category": "Club meetings"}]}
    ai = Meanwhile(said, lambda: app.do("category_merge", name="Club meetings", into="Social"))
    assert rate_upcoming(app.conn, app.now_utc, client=ai) == 1
    ratings = kv_get(app.conn, "event_ratings", {})
    assert ratings["zorb gala"]["category"] == "Social" and facts(app, old)[0] == "Social"
    # put by the AI in the one that's gone by then: rated, and asked about again rather than kept there
    assert ratings["chess club"]["level"] == "likely" and "category" not in ratings["chess club"]


def test_a_rating_made_while_the_ai_answers_is_kept(app: App) -> None:
    event(app, "Chess Club")

    def also() -> None:
        kv_set(app.conn, "event_ratings", {"poker": {"level": "optional", "reason": "a game", "category": ""}})

    said = {"events": [{"title": "Chess Club", "level": "likely", "reason": "a club", "category": "Social"}]}
    rate_upcoming(app.conn, app.now_utc, client=Meanwhile(said, also))
    assert set(kv_get(app.conn, "event_ratings", {})) == {"poker", "chess club"}
