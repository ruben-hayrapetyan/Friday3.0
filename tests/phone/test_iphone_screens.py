"""What Friday for iPhone's screens have to keep, read from their source (23 Dec, the audit): they can't be drawn
here without a simulator, and what decides is in plain functions the logic tests hold (iPhone/Tests/main.swift). Here,
that the screens ask those functions, and what only a view can get wrong: a time cut at a larger text size, a row that
opens nothing."""

import re
from pathlib import Path

IPHONE = Path(__file__).resolve().parents[2] / "iPhone"


def source(name: str) -> str:
    return (IPHONE / name).read_text()


def piece(name: str, start: str, end: str = "\n}\n") -> str:
    """The part of a file from `start` to the next `end`: a struct, or a function of one."""
    text = source(name)
    assert start in text, f"{name} has no {start}"
    return text[text.index(start) :].split(end)[0]


def after(text: str, start: str) -> str:
    assert start in text, f"no {start}"
    return text[text.index(start) :]


def test_the_calendars_day_is_set_one_way_so_today_stays_today() -> None:
    """Chosen in Month, by "Show on the calendar" or by a widget, today was kept as its date: yesterday, by morning."""
    for file in sorted((IPHONE / "Sources").glob("*.swift")):
        for set_to in re.findall(r"place\.day = (.+)", file.read_text()):
            if file.name == "FridayPhoneApp.swift" and "samples.store?.made" in set_to:
                continue  # the screen tests' own: a day on, while a finger holds a block
            assert set_to.startswith("nil"), f"{file.name}: place.day = {set_to}; use place.show(day, today:)"
    assert "self.day = Day.keeping(day, today: today)" in piece("Sources/Place.swift", "final class Place")


def test_the_due_row_keeps_no_ticks_of_its_own() -> None:
    """After Undo its line stayed crossed out and its circle dead: the snapshot's dues say what's ticked."""
    assert "@State" not in piece("Sources/Calendar.swift", "struct DueMarks: View")


def test_every_all_day_event_opens_its_card() -> None:
    """The day's row, the month's list and the week's list: each a button, as every other event's."""
    row = piece("Sources/Calendar.swift", "struct AllDayRow: View")
    assert "Button { opened = event }" in row and "allDayTitle(" in row
    for name, view in (
        ("Sources/Month.swift", "struct DayList: View"),
        ("Sources/Calendar.swift", "struct Agenda: View"),
    ):
        listed = piece(name, view)
        assert "s.listed(day" in listed and "s.words.listTime(block)" in listed, view
        assert "Button { opened = block }" in listed, view


def test_a_time_beside_the_hours_is_never_cut() -> None:
    """One text size up, the red "12:45pm" read "12:4…" in its fixed column."""
    gutter = piece("Sources/Calendar.swift", "func inGutter()", "\n    }\n")
    assert "lineLimit(1).minimumScaleFactor(" in gutter
    assert source("Sources/Calendar.swift").count("DayTimeline.gutter - 10") == 1, "a label there by a way of its own"
    ruler = piece("Sources/NowSheet.swift", "ForEach(slice.marks", "\n        .frame(height: height)")
    for time in ("words.clockTime(mark)", "words.clockTime(now)"):
        label = after(ruler, time)[:260]
        assert "lineLimit(1).minimumScaleFactor(" in label, f"{time} can run over the dot"
    assert "frame(width: 74" not in source("Sources/TodoDetail.swift"), "a larger “Tomorrow” is wider than 74"


def test_a_tiles_words_follow_the_phones_text_size() -> None:
    tile = piece("Sources/Calendar.swift", "struct BlockTile: View")
    assert "@ScaledMetric" in tile and "Day.tileText(" in tile and "text.title" in tile and "text.time" in tile
    button = piece("Sources/Calendar.swift", "struct BigButton: View")
    assert ".minimumScaleFactor(" in button and ".lineLimit(1).fixedSize()" not in button


def test_an_empty_days_words_are_where_you_look() -> None:
    """They were under the last hour, a screen or two down."""
    day = piece("Sources/Calendar.swift", "struct DayTimeline: View", "\n    /// The day's empty time")
    said = day.split(".overlay {\n                if let words = s.nothingOn(")
    assert len(said) == 2, "not over the hours"
    assert ".allowsHitTesting(false)" in said[1], "a hold on the words still makes an event"


def test_a_headings_own_face_grows_once() -> None:
    """Its size was read at the phone's text size already, and `relativeTo` grew it again."""
    head = piece("Sources/Look.swift", "static func head(", "\n    }\n")
    assert "UITraitCollection(preferredContentSizeCategory: .large)" in head


def test_the_live_timers_count_is_whole_past_an_hour() -> None:
    """The Dynamic Island gave "1:23:45" the room of "59:59". One count draws it everywhere, and shrinks to fit."""
    count = piece("Glances/Shared/GlanceViews.swift", "struct TimerCount: View")
    assert ".lineLimit(1).minimumScaleFactor(0.7)" in count and "alignment: .trailing" in count
    for name in ("Glances/FridayGlances.swift", "Glances/Shared/GlanceViews.swift", "Sources/GlanceSync.swift"):
        assert "Text(state.sittingFrom, style: .timer)" not in source(name), (
            f"{name}: a count of its own; use TimerCount"
        )
    assert source("Glances/FridayGlances.swift").count("TimerCount(") == 2, "the island, small and held open"
    assert "TimerCount(" in piece("Sources/GlanceSync.swift", "struct GlancePreview: View"), (
        "and as the app previews it"
    )


def test_a_filled_buttons_words_are_readable_in_the_dark() -> None:
    """White on the pale accent read at 2 to 1 on Pick this, and on Done in the island: `prominent()` has its ink."""
    for file in sorted(IPHONE.glob("[SG]*/**/*.swift")):
        filled = [line for line in file.read_text().splitlines() if ".buttonStyle(.borderedProminent)" in line]
        assert all("buttonStyle(.borderedProminent).foregroundStyle(Look.onAccent)" in line for line in filled) and (
            not filled or file.name == "Look.swift"
        ), f"{file.name}: {filled}; use .prominent()"


def test_pause_and_done_name_the_timer_you_see() -> None:
    """With no id the Mac stops whichever it has as the main one by then: another task was marked done."""
    for name in ("Sources/NowBar.swift", "Sources/NowSheet.swift", "Sources/Calendar.swift"):
        assert re.search(r"phone\.stop\((?!done:)", source(name)) and "phone.stop(done:" not in source(name), name


def test_a_sheet_closes_before_its_change_is_sent() -> None:
    """Sending waits for iCloud: a deleted to-do's card said "It's no longer on your list." until it answered."""
    for file in sorted((IPHONE / "Sources").glob("*.swift")):
        late = re.search(r"await phone\.[^\n]*\)(; |\n\s*)dismiss\(\)", file.read_text())
        assert late is None, f"{file.name}: {late.group(0) if late else ''}; dismiss() first"


def test_a_timers_time_wheel_reads_the_plans_clock_and_has_no_range() -> None:
    """A range has a day, the wheel hasn't: a time before midnight sprang back to now."""
    fix = piece("Sources/NowSheet.swift", "struct TimeFix: View")
    wheel = after(fix, "DatePicker(").split("displayedComponents")[0]
    assert "in:" not in wheel and ".environment(\\.timeZone, TimeZone(identifier: s.timezone)" in fix
    assert "Words.lately(" in fix and "pickedWords(at," in fix and ".disabled(!said.ok)" in fix


def test_to_do_and_the_inbox_go_by_the_clock() -> None:
    """Left open overnight with the Mac asleep, "Tomorrow" was today and nothing newly late was red."""
    for name, view in (
        ("Sources/Todo.swift", "struct TodoView: View"),
        ("Sources/Screens.swift", "struct InboxView: View"),
    ):
        listed = piece(name, view)
        assert "TimelineView(.periodic(from: .now, by: 30)) { context in" in listed, view
        assert "Clock.now(context.date)" in listed, view
    assert "Clock.now(" not in piece("Sources/Screens.swift", "struct DecisionCard: View"), (
        "its day comes from the list"
    )


def test_a_toast_ends_only_itself() -> None:
    """Its sleep cut short (the next one said, a sheet closed) dismissed whatever was being said by then."""
    toast = piece("Sources/Screens.swift", "struct Toast: View")
    assert ".task(id: said.id)" in toast and "if phone.saysAloud(said)" in toast
    assert "do { try await Task.sleep(nanoseconds: 6_000_000_000) } catch { return }" in toast


def test_the_first_screen_scrolls_when_its_words_are_large() -> None:
    first = piece("Sources/Screens.swift", "struct NoMacView: View")
    assert "ScrollView {" in first and "minHeight: screen.size.height" in first
    assert ".scrollBounceBehavior(.basedOnSize)" in first, "still, when it all fits"


def test_the_other_meals_wrap_when_they_dont_fit() -> None:
    meals = piece("Sources/MealsSleep.swift", "private func mealsCard(")
    wraps = after(meals, "ViewThatFits(in: .horizontal)")
    assert wraps.index("HStack") < wraps.index("GridRow") < wraps.index("VStack"), (
        "a row, two by two, one under another"
    )


def test_a_widget_draws_its_own_moment_and_no_made_up_plan() -> None:
    mac = (IPHONE.parent / "Mac" / "Glances" / "MacGlances.swift").read_text()
    for text in (source("Glances/FridayGlances.swift"), mac):
        assert "at: entry.date" in text, "its ring as of the entry, not as of when iOS draws it"
        assert "entries.isEmpty ? [noPlan] : entries" in text
        assert "context.isPreview ? placeholder(in: context) : noPlan" in text, "the made-up one in the gallery alone"
    views = source("Glances/Shared/GlanceViews.swift")
    assert views.count("at: at)") == 2 and "Date() < to" not in views


def test_the_island_wears_fridays_appearance_whichever_is_drawn_first() -> None:
    island = source("Glances/FridayGlances.swift").split("dynamicIsland: { context in")[1]
    assert "Look.wear(state.look)" in island.split("return DynamicIsland")[0]
    assert "Look.wear(state.look)" in piece("Glances/Shared/GlanceViews.swift", "struct TimerMore: View")


def test_voiceovers_actions_on_a_to_do_are_its_swipes() -> None:
    """A to-do still being sent has no swipes, and one done has no Start: the Mac refused both."""
    row = piece("Sources/Todo.swift", "struct TodoRow: View")
    actions = after(row, ".accessibilityActions {").split('.accessibilityIdentifier("todo.row")')[0]
    assert "if !sending {" in actions and 'if !isDone { Button("Start the timer")' in actions
    assert ".accessibilityAction(named:" not in row


def test_a_glances_tap_closes_what_covers_it() -> None:
    """The Now sheet, or a card, stayed over the day the widget asked for: Place holds what's open, and closes it."""
    place = piece("Sources/Place.swift", "final class Place")
    for opened in ("nowOpen", "otherWays", "choosing", "breakOpen", "block", "due", "todo"):
        assert re.search(rf"@Published var {opened}\b", place), opened
    assert "(nowOpen, otherWays, choosing, breakOpen, due, todo) = (false, false, false, nil, nil, nil)" in place
    assert "if !writing { block = nil }" in place  # the card an event is being edited from stays (24 Dec)
    assert "place.follow(link" in source("Sources/Screens.swift")
    for name, card in (("Calendar", "block"), ("Calendar", "due"), ("Todo", "todo")):
        assert f".sheet(item: $place.{card})" in source(f"Sources/{name}.swift"), f"{card}: a card of the view's own"


def test_the_screens_say_what_the_tested_rules_decide() -> None:
    asked = {
        "Sources/MealsSleep.swift": ("s.sleepTap(at: now)", "s.sleepQuiet(at: now)", "s.mealsToday(at: now)"),
        "Sources/Screens.swift": ("s.inboxWords", "Phone.cloudWords(", "Phone.firstWords("),
        "Sources/Todo.swift": ("s.todoEmpty(view", "Lists.typed(was, now)"),
        "Sources/OtherWaysView.swift": ("OtherWays.stale(ways.finding",),
        "Sources/Sheets.swift": ("editing.flatMap(s.calendarWords)",),
        "Sources/Calendar.swift": ("s.calendarWords(event)", "Day.pinnable(", "Day.saves(", "phone.saysPlanned("),
        "Sources/Breaks.swift": ("Lists.breakEmpty(v)",),
    }
    for name, rules in asked.items():
        for rule in rules:
            assert rule in source(name), f"{name} no longer asks {rule}"
