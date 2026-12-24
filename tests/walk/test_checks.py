"""The walk's own rules (checks.js) on made-up pages in headless Chrome and headless WebKit: each finds what it's for
and leaves alone what's fine (a check that can't fail is no check: 30 Nov, the layout check's own tests); and WebKit's
stand-in for Selenium (walk.WebKit) does what the walk asks of a browser. FRIDAY_WALK=checks runs only these, in
seconds.
"""

from __future__ import annotations

import urllib.parse

import pytest

# the Now bar after the bar of picked things in the page, as in the app (Shell draws it after the page): at the same
# z-index it's the one on top
DOCK = (
    '<div data-tour="now" style="position:fixed;left:100px;right:100px;bottom:0;height:147px;'
    'background:#333;z-index:8"></div>'
)
ADD = "document.body.insertAdjacentHTML('beforeend', arguments[0])"


def bar(bottom: int, z: int = 8) -> str:
    return (
        '<div aria-label="1 block picked" class="fr-float" '
        f'style="position:fixed;left:50px;right:50px;bottom:{bottom}px;height:44px;z-index:{z};background:#eee">'
        '<button style="margin:8px 0 0 160px">Done</button><button>Delete</button></div>'
    )


def card(top: int, left: int = 1076) -> str:
    return (
        '<aside class="fr-float fr-block-card" '
        f'style="position:absolute;left:{left}px;top:{top}px;width:340px;height:300px;background:#fff">'
        "<h2>Gym</h2><button>Skip it</button></aside>"
    )


class Page:
    def __init__(self, driver):
        self.driver = driver

    def show(self, body: str) -> Page:
        from tests.walk.walk import CHECKS

        html = f'<!doctype html><body style="margin:0;font:13px sans-serif;height:100vh">{body}</body>'
        self.driver.get("data:text/html," + urllib.parse.quote(html))
        self.driver.execute_script(f"window.__walk = {CHECKS}")
        return self

    def call(self, check: str, *args):
        return self.driver.execute_script(f"return window.__walk.{check}(...arguments)", *args)

    def add(self, html: str) -> None:
        """Something arriving on the page, as a press would bring it."""
        self.driver.execute_script(ADD, html)


def opened(name: str):
    from selenium.common.exceptions import WebDriverException

    from tests.walk.walk import open_browser

    try:
        return open_browser(name)
    except WebDriverException as e:
        pytest.skip(f"{name} can't be driven here: {str(e).splitlines()[0][:200]}")


@pytest.fixture(scope="module", params=["chrome", "webkit"])
def page(request):
    driver = opened(request.param)
    driver.set_window_rect(width=1440, height=900)
    yield Page(driver)
    driver.quit()


# WebKit's stand-in for Selenium: what the walk calls, answered as Selenium answers it

PRESSES = """<button id="b" onclick="this.dataset.n = (+(this.dataset.n || 0) + 1)"
 style="position:absolute;left:100px;top:100px;width:120px;height:40px">Press</button>
<script>
window.seen = []
addEventListener("keydown", (e) => seen.push((e.metaKey ? "Meta+" : "") + e.key))
addEventListener("click", (e) =>
  seen.push("click" + (e.metaKey ? " with Meta" : "") + " at " + e.clientX + "," + e.clientY))
</script>"""


@pytest.fixture(scope="module")
def webkit():
    driver = opened("webkit")
    yield driver
    driver.quit()


def test_webkit_runs_a_scripts_body_with_its_arguments(webkit):
    webkit.get("data:text/html," + urllib.parse.quote(PRESSES))
    assert webkit.execute_script("return arguments[0] + arguments[1]", 2, 3) == 5
    assert webkit.execute_script("return [innerWidth > 0, document.title]") == [True, ""]
    assert webkit.execute_script("document.body.dataset.x = 1") is None


def test_webkit_waits_for_an_async_scripts_answer(webkit):
    webkit.get("data:text/html," + urllib.parse.quote(PRESSES))
    said = "const done = arguments[arguments.length - 1]; setTimeout(() => done(arguments[0] * 2), 50)"
    assert webkit.execute_async_script(said, 21) == 42


def test_webkit_hands_back_an_element_that_presses_and_goes_back_in(webkit):
    from tests.walk.walk import Found

    webkit.get("data:text/html," + urllib.parse.quote(PRESSES))
    button = webkit.execute_script("return document.getElementById('b')")
    assert isinstance(button, Found)
    button.click()
    webkit.execute_script("arguments[0].click()", button)
    assert webkit.execute_script("return document.getElementById('b').dataset.n") == "2"


def test_webkit_presses_keys_and_points_with_and_without_command(webkit):
    webkit.get("data:text/html," + urllib.parse.quote(PRESSES))
    webkit.press("Escape")
    webkit.press("k", meta=True)
    webkit.click_at(150, 120)
    webkit.click_at(160, 110, meta=True)
    assert webkit.execute_script("return seen") == [
        "Escape",
        "Meta+Meta",  # the Meta key's own press says Meta is down
        "Meta+k",
        "click at 150,120",
        "Meta+Meta",
        "click with Meta at 160,110",
    ]


def test_webkit_is_the_size_asked_with_no_frame(webkit):
    for w, h in [(1440, 900), (390, 844)]:
        webkit.set_window_rect(width=w, height=h)
        assert webkit.execute_script("return [innerWidth, innerHeight]") == [w, h]


def test_webkit_says_a_broken_script_as_selenium_does(webkit):
    from selenium.common.exceptions import WebDriverException

    webkit.get("data:text/html," + urllib.parse.quote(PRESSES))
    with pytest.raises(WebDriverException):
        webkit.execute_script("return no_such_thing.at_all")


def test_webkit_keeps_the_apps_service_worker_out(webkit):
    # as Chrome's is bypassed: the worker held the browser's six connections to the server (3 Dec)
    assert webkit.page.context._impl_obj._options.get("serviceWorkers") == "block"


def test_a_bar_under_the_taller_now_bar_is_found(page):
    """The user's screenshot, 3 Dec: the bar at a fixed 96px, the Now bar 147px tall over it."""
    assert page.show(bar(96) + DOCK).call("buried", '[aria-label$=" picked"]')


def test_a_bar_above_the_now_bar_is_fine(page):
    assert page.show(bar(159) + DOCK).call("buried", '[aria-label$=" picked"]') == []


def test_a_bar_drawn_over_the_now_bar_is_fine(page):
    assert page.show(bar(96, z=30) + DOCK).call("buried", '[aria-label$=" picked"]') == []


def test_what_a_press_opened_is_the_new_thing_whole_and_on_top(page):
    page.show('<main style="height:600px"><p>The week</p></main>').call("mark")
    page.add(card(72))
    opened = page.call("opened")
    assert opened and "Gym" in opened["text"]
    assert opened["rect"][1] == 72 and opened["past"] == 0 and opened["onTop"] == 1


def test_nothing_new_is_nothing_opened(page):
    page.show('<main style="height:600px"><p>The week</p></main>').call("mark")
    assert page.call("opened") is None


def test_a_card_at_the_windows_foot_is_told_by_where_it_is(page):
    """A card 600px down a 900px window: past the walk's 40% (test_walk.open_block)."""
    page.show("").call("mark")
    page.add(card(600))
    opened = page.call("opened")
    assert opened["rect"][1] > opened["window"][1] * 0.4


def test_a_card_past_the_right_edge_is_found(page):
    page.show("").call("mark")
    page.add(card(72, left=1300))
    assert page.call("opened")["past"] > 1


def test_a_card_under_something_else_is_found(page):
    veil = '<div style="position:fixed;left:0;right:0;top:0;height:900px;z-index:50;background:rgba(0,0,0,.4)"></div>'
    page.show(veil).call("mark")
    page.add(card(72))
    opened = page.call("opened")
    assert opened["onTop"] < 0.9 and opened["coveredBy"]


def test_a_block_under_other_work_isnt_pressed(page):
    """An event you're not going to is drawn behind work (plan/layers.ts): nothing of it to press, so it isn't."""
    box = "position:absolute;top:10px;width:180px;height:40px;background:#ccc"
    page.show(
        f'<div data-block-key="F1" style="{box};left:10px">Salsa</div>'
        '<div data-block-key="T2@x" style="position:absolute;left:10px;top:5px;width:180px;height:60px;z-index:1">'
        "Prep</div>"
        f'<div data-block-key="F3" style="{box};left:300px">Lecture</div>'
    )
    assert [b["key"] for b in page.call("blocks", "F", 10)] == ["F3"]
    assert page.call("aim", "F1") is None and page.call("aim", "F3")["title"] == "Lecture"


def test_a_button_scrolled_down_its_own_card_isnt_buried(page):
    page.show(
        '<aside aria-label="card" style="position:fixed;top:10px;left:10px;width:300px;height:120px;overflow:auto">'
        '<div style="height:400px"></div><button>Delete</button></aside>'
    )
    assert page.call("buried", '[aria-label="card"]') == []


@pytest.mark.parametrize("words", ["Research", "Research: Brightline all-hands talk"])
def test_a_todos_row_is_pressed_on_its_title_with_its_projects_name_or_without(page, words):
    # 24 Dec, Kira at a phone's width: a step's words go on with its project's, so the walk took the row's middle, its
    # length, whose box opened in place of its details
    page.show(f"""<div class=row title="Research: click for everything about it" style="width:340px">
      <div style="height:20px"><span id=words>{words}</span></div>
      <div style="height:20px"><span style="margin-left:20px">1h 15m</span></div></div>""")
    row = page.call("row", ".row", 0)
    assert row["title"] == "Research"
    under = "return document.elementFromPoint(arguments[0], arguments[1]).id"
    assert page.driver.execute_script(under, row["x"], row["y"]) == "words"


def test_the_pages_error_boundary_is_an_error(page):
    page.show('<div role="alert"><span>Something on this page broke</span><code>x is undefined</code></div>')
    assert page.call("errors") == ["the page broke: x is undefined"]
    page.show("<p>Fine</p>").call("listen")
    assert page.call("errors") == []


def test_a_panel_down_to_the_foot_under_the_now_bar_is_by_design(page):
    """The to-do's details run to the window's foot and the Now bar floats over their foot (now/dockRoom.ts)."""
    panel = '<aside style="position:fixed;right:0;top:60px;bottom:0;width:400px;background:#fff">Essay</aside>'
    page.show(DOCK).call("mark")
    page.add(panel)
    opened = page.call("opened")
    assert opened["onTop"] < 1 and opened["underDockAtFoot"]


def test_a_card_ending_above_the_foot_under_the_now_bar_is_not(page):
    page.show(DOCK).call("mark")
    # its foot 90px above the window's, under the Now bar (147px tall): from the page's height, not the window's (a
    # window's frame is Chrome's, ~110px; WebKit's page is the whole size asked)
    page.add(card(page.driver.execute_script("return innerHeight") - 390))
    opened = page.call("opened")
    assert opened["onTop"] < 0.9 and not opened["underDockAtFoot"]


def test_a_panel_hidden_in_the_page_counts_as_opened_when_it_shows(page):
    """On a phone a to-do's details are shown again, not made anew: the panel, not a part of it, is what opened."""
    page.show(
        '<aside id="p" style="display:none;position:fixed;inset:60px 0 0 0;background:#fff">'
        '<h2>Written HW 9</h2><div style="height:20px;width:300px;background:#9c9">How long it takes</div></aside>'
    ).call("mark")
    page.driver.execute_script("document.getElementById('p').style.display = 'block'")
    opened = page.call("opened")
    assert opened and "Written HW 9" in opened["text"]


def test_the_walk_takes_no_screen_unless_asked(monkeypatch):
    """4 Dec, the user: the Safari walk "keeps popping to the front of my screen" (Safari can't run hidden). By
    default the walk's browsers are ones that run with no window; Safari isn't one of them any more."""
    from tests.walk.conftest import chosen_browsers
    from tests.walk.walk import open_browser

    monkeypatch.delenv("FRIDAY_WALK_BROWSERS", raising=False)
    monkeypatch.delenv("FRIDAY_WALK_HEADED", raising=False)
    assert chosen_browsers() == ["chrome", "webkit"]
    with pytest.raises(ValueError, match="no browser called safari"):
        open_browser("safari")
    driver = opened("webkit")
    try:
        assert driver.headless
    finally:
        driver.quit()
