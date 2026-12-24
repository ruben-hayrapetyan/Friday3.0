"""The site's own scripts, run on its pages in a made-up browser (browser.cjs): the invite page, the contact form and
the home page's week (23 Dec, the audit). What only a stylesheet hides or shows is read from the stylesheet."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Safari/605.1.15"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148"
ANDROID = "Mozilla/5.0 (Linux; Android 16; Pixel 10) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140 Mobile Safari"
LINUX = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140 Safari/537.36"
WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140 Safari/537.36"
OK = {"body": {"state": "ok", "name": "Ana", "hours": 23, "serial": "7F3A"}}
YOURS = {"body": {"state": "yours", "name": "Ana", "downloads": {"mac": "0.9.1", "linux": "0.9.1"}}}


def run(tmp_path: Path, page: str, scripts: list[str], steps: list[dict], **scene: object) -> list:
    if not shutil.which("node"):
        pytest.skip("node isn't installed")
    asked = {"page": str(SITE / page), "scripts": [str(SITE / s) for s in scripts], "steps": steps, **scene}
    (tmp_path / "scene.json").write_text(json.dumps(asked))
    ran = subprocess.run(["node", str(ROOT / "site-tests" / "browser.cjs"), str(tmp_path / "scene.json")],
                         capture_output=True, text=True)  # fmt: skip
    assert ran.returncode == 0, ran.stderr
    return json.loads(ran.stdout.strip().splitlines()[-1])


def invite(tmp_path: Path, steps: list[dict], answers: dict, **scene: object) -> list:
    """The invite page with a link's invite in the address, on a Mac unless said."""
    scene = {"url": "https://friday-scheduler.com/join#abc", "agent": MAC, "platform": "MacIntel"} | scene
    return run(tmp_path, "join.html", ["join.js"], steps, answers=answers, **scene)


OPENED = {"wait": 8000}  # the reveal has played


def css_rules(name: str) -> list[tuple[str, str]]:
    text = re.sub(r"/\*.*?\*/", "", (SITE / name).read_text(), flags=re.S)
    return [(s.strip(), body) for one, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text) for s in one.split(",")]


# The invite page


def test_the_right_link_pasted_into_the_same_tab_is_looked_at(tmp_path: Path) -> None:
    """Links differ only after the #, which a browser takes for a move within the page, so nothing was looked at."""
    none = {"/test/invite": [{"body": {"state": "none"}}]}
    steps = [
        OPENED,
        {"see": "[seen.reloads, $('main').getAttribute('data-state')]"},
        {"hash": "#whole", "see": "seen.reloads"},
    ]
    for url in ("https://friday-scheduler.com/join", "https://friday-scheduler.com/join#cut"):
        assert invite(tmp_path, steps, none, url=url) == [[0, "none"], 1]


@pytest.mark.parametrize("width", [390, 1440])
def test_the_torn_stub_is_gone_once_it_has_fallen(tmp_path: Path, width: int) -> None:
    """It stayed where it landed: under the page's end on a computer, over the cards and their buttons on a phone."""
    steps = [
        OPENED,
        {"click": "#accept"},
        {"wait": 1100, "see": "shows($('#stub'))"},
        {"wait": 400, "see": "shows($('#stub'))"},
    ]
    assert invite(tmp_path, steps, {"/test/invite": [OK], "/test/accept": [YOURS]}, width=width) == [True, False]
    drop = re.search(r"\.stub\.falling \{ animation: drop ([\d.]+)s", (SITE / "join.css").read_text())
    assert drop and float(drop[1]) <= 1.2  # it's hidden after the fall, not during it


def shown_on(system: str | None, selector_class: str) -> bool:
    """Whether the stylesheet shows .on-mac or .off-mac to this one (`data-system`, none on a Mac)."""
    hidden = [s for s, body in css_rules("join.css") if selector_class in s and re.search(r"display:\s*none", body)]
    assert hidden
    away = "[data-system]"
    assert all(away in s for s in hidden)
    return not any((f":not({away})" in s) != (system is not None) for s in hidden)


@pytest.mark.parametrize(("agent", "platform", "touch", "system"), [
    (IPHONE, "iPhone", 5, "phone"), (ANDROID, "Linux armv81", 5, "phone"), (MAC, "MacIntel", 5, "phone"),  # an iPad
    (MAC, "MacIntel", 0, None), (LINUX, "Linux x86_64", 0, "linux"), (WINDOWS, "Win32", 0, "other"),
    (WINDOWS, "Win32", 10, "other"),  # with a touch screen
])  # fmt: skip
def test_only_a_mac_is_offered_to_join_as_this_mac(
    tmp_path: Path, agent: str, platform: str, touch: int, system: str | None
) -> None:
    """It opened Friday for iPhone on today, or nothing, with a pass used up and the Mac not joined. 24 Dec, the audit:
    Windows and Linux were still offered it, with a Mac's download; a phone alone had been told."""
    steps = [OPENED, {"see": "[$('main').getAttribute('data-system'), !!$('#join-mac').closest('.on-mac'), "
                             "!!$('#mac-form').closest('.on-mac'), words($('#get-mac .off-mac'))]"}]  # fmt: skip
    seen = invite(tmp_path, steps, {"/test/invite": [YOURS]}, agent=agent, platform=platform, touch=touch)[0]
    assert seen[:3] == [system, True, True] and "Open this link on your Mac" in seen[3]
    assert shown_on(system, ".on-mac") is (system is None)
    assert shown_on(system, ".off-mac") is (system is not None)


def test_what_is_hidden_is_hidden_whatever_its_layout() -> None:
    """`.getting .row form { display: contents }` won over `hidden`, so "Download test users' version" showed with no
    such version there, and led to a bare "No such download."."""
    important = {s: body for s, body in css_rules("join.css") if re.search(r"display:[^;]*!important", body)}
    assert list(important) == [".invite [hidden]"] and "none" in important[".invite [hidden]"]
    assert '<main class="wrap invite"' in (SITE / "join.html").read_text()


def test_the_download_of_a_version_that_isnt_there_is_hidden(tmp_path: Path) -> None:
    none = {"body": YOURS["body"] | {"downloads": {"mac": None, "linux": None}}}
    steps = [OPENED, {"see": "['#mac-form', '#mac-public', '#linux-ask', '#linux-none'].map((q) => shows($(q)))"}]
    assert invite(tmp_path, steps, {"/test/invite": [none]}) == [[False, True, False, True]]
    assert invite(tmp_path, steps, {"/test/invite": [YOURS]}) == [[True, False, True, False]]


def test_nothing_is_said_of_an_invite_before_its_looked_at() -> None:
    """With reduced motion there's no cover over the page: it said "You're invited", with Accept to press, of an invite
    that had run out, until the site answered; and a late answer put an accepted one back."""
    page = (SITE / "join.html").read_text()
    assert 'data-state="checking"' in page and '<span class="checking">Checking your invite…</span>' in page
    hides = [s for s, body in css_rules("join.css") if re.search(r"display:\s*none", body)]
    for part in ("ok", "both"):
        rules = [s for s in hides if s.endswith(f" .{part}")]
        assert rules and all('"checking"' not in s for s in rules), part
    assert '.invite:not([data-state="checking"]) .checking' in hides


def test_too_many_passes_says_what_to_do_on_a_mac_and_shows_how(tmp_path: Path) -> None:
    """It spoke of install lines, which only Linux has."""
    limited = {"status": 429, "body": {"state": "limited"}}
    steps = [OPENED, {"click": "#join-mac", "wait": 10},
             {"see": "[words($('#get-mac .said')), $('main').classList.contains('joined'), seen.went]"},
             {"click": "#linux-line", "wait": 10}, {"see": "words($('#get-linux .said'))"}]  # fmt: skip
    mac, linux = invite(tmp_path, steps, {"/test/invite": [YOURS], "/test/pass": [limited]})
    assert "line" not in mac[0] and "Settings → Updates" in mac[0] and mac[1:] == [True, []]
    assert "lines" in linux


@pytest.mark.parametrize(("button", "card"), [("#join-mac", "#get-mac"), ("#linux-line", "#get-linux")])
def test_what_went_wrong_goes_when_its_tried_again(tmp_path: Path, button: str, card: str) -> None:
    passes = ["offline", {"body": {"pass": "p" * 24}, "after": 500}]
    see = {"see": f"$$('{card} .said').filter(shows).map(words)"}
    steps = [OPENED, {"click": button, "wait": 10}, see, {"click": button}, see, {"wait": 600}, see]
    first, during, after = invite(tmp_path, steps, {"/test/invite": [YOURS], "/test/pass": passes})
    assert first == ["Friday's site didn't answer: check your connection and try again."]
    assert during == after == []


def test_another_install_line_can_be_made_for_another_computer(tmp_path: Path) -> None:
    """The button went with the first line, and that one works once."""
    passes = [{"body": {"pass": "first-pass"}}, {"body": {"pass": "second-pass"}}]
    see = {"see": "[shows($('#linux-line')), words($('#linux-line')), shows($('#linux-box')), words($('#linux-wget')), "
                  "words($('#linux-curl')), words($('#copy-wget'))]"}  # fmt: skip
    ask = {"click": "#linux-line", "wait": 10}
    steps = [OPENED, ask, see, {"click": "#copy-wget"}, see, ask, see]
    seen = invite(tmp_path, steps, {"/test/invite": [YOURS], "/test/pass": passes}, agent=LINUX)
    for n, given in ((0, "first-pass"), (2, "second-pass")):
        assert seen[n][:3] == [True, "Make another line", True] and seen[n][5] == "Copy"
        assert given in seen[n][3] and given in seen[n][4]
    assert seen[1][5] == "Copied"


@pytest.mark.parametrize(("button", "words"), [("#copy-wget", "Copy"), ("#copy-curl", "Copy"), ("#copy", "Copy link"),
                                               ("#copy-phone", "Copy link")])  # fmt: skip
def test_copied_is_said_for_a_moment(tmp_path: Path, button: str, words: str) -> None:
    see = {"see": f"words($('{button}'))"}
    steps = [OPENED, {"click": "#linux-line", "wait": 10}, {"click": button}, see, {"click": button, "wait": 1700}, see,
             {"see": "seen.copied.length"}]  # fmt: skip
    passes = [{"body": {"pass": "first-pass"}}]
    assert invite(tmp_path, steps, {"/test/invite": [YOURS], "/test/pass": passes}) == ["Copied", words, 2]


# The contact form


WRITTEN = {"email": "ana@example.com", "name": "Ana", "message": "A long message.\nWith two lines."}


def write(kind: str = "idea") -> list[dict]:
    typed = [{"type": f'[name="{k}"]', "value": v} for k, v in WRITTEN.items()]
    return [*typed, {"see": f"($('form.contact').elements.kind.value = '{kind}', null)"}]


@pytest.mark.parametrize("clock", [0, 1_000, 1_766_000_000_000, 9_999_999_999_999])
def test_the_form_sends_how_long_the_page_was_open(tmp_path: Path, clock: int) -> None:
    """It sent when the page opened by the visitor's clock; the site took that from its own, and a clock ahead of it
    made the message a bot's: dropped, with "Thanks, it's sent"."""
    steps = [{"wait": 45_000}, {"submit": "form.contact"}, {"see": "$('[name=\"spent\"]').value"}]
    spent = run(tmp_path, "contact.html", ["site.js"], steps, clock=clock)[0]
    assert spent.isdigit() and 45_000 <= int(spent) < 45_100
    page = (SITE / "contact.html").read_text()
    assert '<input type="hidden" name="spent" data-spent>' in page and "started" not in page


def test_a_message_that_wasnt_sent_yet_is_in_the_form_again(tmp_path: Path) -> None:
    """ "Not sent yet" leads back to the form, which was empty."""
    left = run(tmp_path, "contact.html", ["site.js"], [*write(), {"submit": "form.contact"}, {"see": "stored"}])[-1]
    form = "['email', 'name', 'kind', 'message', 'website'].map((k) => $('form.contact').elements[k].value)"
    back = run(tmp_path, "contact.html", ["site.js"], [{"see": form}], stored=left)[0]
    assert back == [WRITTEN["email"], WRITTEN["name"], "idea", WRITTEN["message"], ""]
    # sent: nothing is kept, so the next message starts empty
    assert run(tmp_path, "contact-sent.html", ["site.js"], [{"see": "stored"}], stored=left)[0] == {}
    assert run(tmp_path, "contact-wait.html", ["site.js"], [{"see": "stored"}], stored=left)[0] == left
    assert run(tmp_path, "contact.html", ["site.js"], [{"see": form}])[0] == ["", "", "problem", "", ""]


def test_coming_back_to_the_form_counts_the_time_before(tmp_path: Path) -> None:
    """24 Dec, the audit: "Not sent yet" leads back to the form with the message in it, and pressing Send at once was a
    message sent within seconds: taken for a bot's and dropped, with "Thanks, it's sent"."""
    spent = "$('[name=\"spent\"]').value"
    again = [{"wait": 900}, {"submit": "form.contact"}, {"see": spent}, {"see": "stored"}]
    first = run(tmp_path, "contact.html", ["site.js"], [*write(), {"wait": 40_000}, *again[1:]])
    assert 40_000 <= int(first[-2]) < 40_100
    second = run(tmp_path, "contact.html", ["site.js"], again, stored=first[-1])
    assert 40_900 <= int(second[-2]) < 41_100
    third = run(tmp_path, "contact.html", ["site.js"], again, stored=second[-1])
    assert 41_800 <= int(third[-2]) < 42_100  # and again: all of it
    # written as before, and what was kept before this has no time in it
    old = {"contact": json.dumps(WRITTEN | {"kind": "idea"})}
    assert 900 <= int(run(tmp_path, "contact.html", ["site.js"], again, stored=old)[-2]) < 1000
    # a first visit's quick message is still a bot's, and so is one after a message that was sent
    assert int(run(tmp_path, "contact.html", ["site.js"], again)[-2]) < 1000


def test_a_browser_that_keeps_nothing_still_sends(tmp_path: Path) -> None:
    """Private windows and strict settings refuse the storage: the form works as without it."""
    for page in ("contact.html", "contact-sent.html", "index.html"):
        run(tmp_path, page, ["site.js"], [{"see": "1"}], stored=None)
    steps = [*write(), {"wait": 5000}, {"submit": "form.contact"}, {"see": "$('[name=\"spent\"]').value > 4999"}]
    assert run(tmp_path, "contact.html", ["site.js"], steps, stored=None)[-1] is True


# The home page's week

TODAY = "$$('.side .today div').map((d) => d.children.map((c) => (c.textContent ?? c).trim()).join(' '))"
DRAWN = ("$$('.grid .block').filter((n) => n.b.d === 1).sort((a, b) => a.b.s - b.b.s)"
         ".map((n) => words(n).replace(/\\d+(:\\d+)?(am|pm)?–.*/, ''))")  # fmt: skip
START = ["11:15am CS Lecture", "12:30pm Lunch", "4pm Shift", "8:15pm Dinner"]


def names(rows: list[str]) -> list[str]:
    return [r.split(" ", 1)[1] for r in rows]


def test_todays_list_is_the_weeks_tuesday_all_along(tmp_path: Path) -> None:
    """It was fixed: the essay before it was typed, and the shift after it had moved to Wednesday."""
    steps = [{"see": f"[{TODAY}, {DRAWN}, words($('.status'))]"}]
    twice = [s for _ in range(400) for s in ({"wait": 100}, *steps)]  # a round takes about 17 seconds
    seen = run(tmp_path, "index.html", ["week.js"], twice)
    for today, drawn, said in seen:
        assert names(today) == drawn, said
    by = {said: today for today, _, said in seen}  # as each is last seen
    assert by["Your week, planned"] == START
    assert "2pm Essay 1/3" in by["Planned 3 hours before Friday"] and "4pm Shift" in by["Planned 3 hours before Friday"]
    assert by["Replanned: 2 moved, nothing else"] == [
        "11:15am CS Lecture", "12:30pm Lunch", "2pm Essay 1/3", "5pm Essay 2/3", "8:15pm Dinner",
    ]  # fmt: skip


def test_todays_list_is_right_with_reduced_motion_and_without_scripts(tmp_path: Path) -> None:
    still = run(tmp_path, "index.html", ["week.js"], [{"see": f"[{TODAY}, {DRAWN}]"}], reduced=True)[0]
    assert names(still[0]) == still[1] and "Shift" not in still[1] and "Essay 2/3" in still[1]
    assert run(tmp_path, "index.html", [], [{"see": TODAY}])[0] == START  # what the page says before week.js draws


def test_each_steps_bar_is_full_when_the_next_begins(tmp_path: Path) -> None:
    """The first stopped at about two thirds, then jumped."""
    bars = "$$('.chapters li').map((li) => parseFloat(li.style['--fill']) || 0)"
    seen = run(tmp_path, "index.html", ["week.js"], [s for _ in range(1200) for s in ({"wait": 16}, {"see": bars})])
    # how full each was seen, before it was simply set to full
    fullest = [max(b[i] for b in seen if b[i] < 100) for i in range(4)]
    assert all(full >= 95 for full in fullest), fullest


def test_the_week_isnt_read_out_over_the_page() -> None:
    """Its line changes six times a round for as long as the page is open, and was announced each time."""
    page = (SITE / "index.html").read_text()
    status = re.search(r'<div class="status"[^>]*>', page)
    assert status and 'aria-live="off"' in status[0]
    board = re.search(r'<div class="app" id="board"[^>]*>', page)
    assert board and 'role="group"' in board[0] and "aria-label=" in board[0]  # said once, by its label
