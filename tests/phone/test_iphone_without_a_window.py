"""Friday for iPhone does what's asked outside its window with no window drawn (23 Dec, the last audit). iOS starts the
app in the background, drawing nothing, for iCloud's silent push and for Pause or Done on the live timer: what those do
was set in a window's `.task`, so until Friday was next opened they did nothing. Read from the app's source, as its
start can't run on this Mac; that the glances hear each change without a window is in iPhone/Tests/main.swift."""

import re
from pathlib import Path

SOURCES = Path(__file__).resolve().parents[2] / "iPhone" / "Sources"
APP = (SOURCES / "FridayPhoneApp.swift").read_text()
SCENE = APP[APP.index("var body: some Scene") :].split("\n}\n")[0]
START = re.search(r"\n    init\(\) \{\n(.*?)\n    \}\n", APP, re.DOTALL)
LISTEN = re.search(r"\n    (?:private )?(?:static )?func outside\(.*?\n    \}\n", APP, re.DOTALL)


def test_the_app_listens_as_it_starts_not_as_a_window_opens() -> None:
    assert START and "outside(" in START[1], "the app's init doesn't set what runs without a window"
    assert LISTEN, "FridayPhoneApp has no outside(…)"
    for what in (
        "GlanceActions.stop =",
        "Pushes.whenPushed =",
        ".onShown",
        "UNUserNotificationCenter.current().delegate",
    ):
        assert what in LISTEN[0], f"{what} isn't set as the app starts"
        assert what not in SCENE, f"{what} waits for a window"


def test_nothing_there_asks_for_the_apps_state_before_it_has_one() -> None:
    """`UIApplication.shared` doesn't exist yet in the app's init: used there, Friday would stop as it opened."""
    assert START and "UIApplication.shared" not in START[1]


def test_opened_again_the_live_timer_starts_for_what_the_mac_began_meanwhile() -> None:
    """iOS lets the live timer start only while Friday is in front, and a push had read the change already, so nothing
    changed as it opened."""
    opened = SCENE[SCENE.index("of: scenePhase") :]
    assert "GlanceSync.update(" in opened


def test_a_push_waits_for_the_widgets_before_ios_puts_friday_back_to_sleep() -> None:
    assert LISTEN and re.search(r"whenPushed = .*?await GlanceSync\.update\(", LISTEN[0], re.DOTALL)


def test_a_sample_weeks_clock_never_reaches_your_own_widgets() -> None:
    """23 Dec, the audit: with See a sample week open, the first plan from your Mac was put in the widgets and the live
    timer on the sample's clock, a Thursday in November. They wait while it's open, and follow as it closes; whether a
    sample has the clock is in iPhone/Tests/main.swift."""
    sync = (SOURCES / "GlanceSync.swift").read_text()
    update = sync[sync.index("static func update(") :]
    assert re.search(r"guard [^\n]*!Clock\.borrowed[^\n]*else \{ return nil \}", update[: update.index("Clock.now()")])
    closing = re.search(r"\.onChange\(of: samples\.phone.*?\n                \}\n", SCENE, re.DOTALL)
    assert closing and "GlanceSync.update(phone.shown)" in closing[0]
