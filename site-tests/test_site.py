"""The download site (step 1). Glass box: build_pages.py wraps each page in
the header and footer, marking the page it is. Black box over HTTP, as served: every page answers, every link and
picture on them resolves on the site, every picture says what it shows, nothing is loaded from elsewhere (no
trackers, H106 privacy), and the download button points at a disk image that is there."""

import functools
import html
import importlib.util
import json
import re
import shutil
import subprocess
import threading
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
SUPPORT = "friday_support@friday-scheduler.com"  # the only address the site shows
PAGES = [
    "index.html",
    "features.html",
    "help.html",
    "privacy.html",
    "whats-new.html",
    "contact.html",
    "contact-sent.html",
    "contact-wait.html",
    "terms.html",
    "404.html",
]


class Parts(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.images: list[dict[str, str | None]] = []
        self.scripts: list[str] = []
        self.ids: set[str] = set()
        self.current: list[str] = []
        self.canonical: list[str] = []  # the page's own https address (H184): named, not loaded

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"] or "")
        if tag == "a" and a.get("href"):
            self.links.append(a["href"] or "")
            if a.get("aria-current") == "page":
                self.current.append(a["href"] or "")
        if tag == "link" and a.get("rel") == "canonical":
            self.canonical.append(a.get("href") or "")
        elif tag == "link" and a.get("href"):
            self.links.append(a["href"] or "")
        if tag == "img":
            self.images.append(a)
        if tag == "script" and a.get("src"):
            self.scripts.append(a["src"] or "")


@pytest.fixture(scope="module")
def site() -> str:
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(SITE))
    handler.log_message = lambda *a: None  # type: ignore[method-assign]
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def fetch(site: str, path: str) -> tuple[int, bytes]:
    with urlopen(site + path) as answer:
        return answer.status, answer.read()


def parsed(site: str, page: str) -> Parts:
    parts = Parts()
    parts.feed(fetch(site, "/" + page)[1].decode())
    return parts


@pytest.mark.parametrize("page", PAGES)
def test_every_page_answers_with_a_title_and_description(site: str, page: str) -> None:
    status, body = fetch(site, "/" + page)
    text = body.decode()
    assert status == 200 and "<title>" in text and 'name="description"' in text


# The only places a page's links lead off the site: Friday's own address (H166), its iPhone app and its code
OUTSIDE = (f"mailto:{SUPPORT}", "https://apps.apple.com/app/id6846520990",
           "https://github.com/ruben-hayrapetyan/Friday3.0")  # fmt: skip


@pytest.mark.parametrize("page", PAGES)
def test_every_link_and_picture_on_a_page_is_on_the_site(site: str, page: str) -> None:
    parts = parsed(site, page)
    for ref in parts.links + parts.scripts + [str(i.get("src")) for i in parts.images]:
        if ref in OUTSIDE and ref in parts.links and ref not in parts.scripts:
            continue  # a link to follow, nothing loaded
        where = urlsplit(ref)
        assert not where.scheme and not where.netloc, f"{page} loads {ref} from elsewhere"
        if where.path.startswith(("/downloads/", "/get/")):
            continue  # the disk image and its counting link: their own tests
        assert fetch(site, where.path or "/" + page)[0] == 200, f"{page}: {ref}"
        if where.fragment and (where.path in ("", "/" + page) or where.path == "/" and page == "index.html"):
            assert where.fragment in parts.ids, f"{page}: #{where.fragment}"


@pytest.mark.parametrize("page", PAGES)
def test_every_picture_says_what_it_shows_or_is_marked_decoration(site: str, page: str) -> None:
    for image in parsed(site, page).images:
        alt = image.get("alt")
        assert alt is not None, image  # alt="" is decoration (the live Friday's poster, labeled by its button)
        assert alt == "" or len(alt) > 20, image


PICTURE = {"src", "srcset", "sizes", "alt", "width", "height", "loading", "decoding", "class", "id", "hidden", "style"}


@pytest.mark.parametrize("page", PAGES)
def test_a_pictures_words_arent_cut_off_by_the_quotes_in_them(site: str, page: str) -> None:
    """23 Dec, the audit: alt="Friday's Ask Claude box with "move my readings..." typed in" ended at the second quote,
    and the rest became attributes of their own (move, my, readings)."""
    for image in parsed(site, page).images:
        stray = {name for name in image if name not in PICTURE and not name.startswith(("data-", "aria-"))}
        assert not stray, image
        assert not re.search(r"\b(with|a|an|the|and|of)\s*$", image.get("alt") or ""), image  # nor ends midway


def test_the_plan_recording_is_described_by_the_days_it_shows() -> None:
    """23 Dec, the audit: the recording shows the essay in two parts, Wednesday 8:30pm-10pm and Thursday 8:30am-9:45am;
    its caption and its label named only Wednesday."""
    page = (SITE / "features.html").read_text()
    figure = next(f for f in page.split("<figure")[1:] if "plan.mp4" in f).split("</figure>")[0]
    label = re.search(r'aria-label="([^"]*)"', figure)
    caption = re.search(r"<figcaption>(.*?)</figcaption>", figure)
    assert label and caption
    for words in (label[1], caption[1]):
        assert "two parts, Wednesday evening and Thursday morning" in words


def test_the_download_button_points_at_a_disk_image_that_is_there(site: str) -> None:
    parts = parsed(site, "index.html")
    links = [link for link in parts.links if link.startswith("/get/") and link.endswith(".dmg")]
    assert links, "no download link"
    image = "/downloads/" + links[0].removeprefix("/get/")  # where the site's counting link sends you
    if not (SITE / image.lstrip("/")).exists():
        pytest.skip("the disk image is kept on the laptop, not in git")
    status, body = fetch(site, image)
    assert status == 200 and len(body) > 100_000_000


def load_builder():  # noqa: ANN201
    spec = importlib.util.spec_from_file_location("build_pages", ROOT / "build_pages.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_wrapper_marks_the_page_it_is_and_keeps_the_body() -> None:
    page = load_builder().page("help.html", "Help · Friday", "How to", "<h1>Help</h1>")
    parts = Parts()
    parts.feed(page)
    assert parts.current == ["/help.html"]
    assert "<h1>Help</h1>" in page and "<title>Help · Friday</title>" in page and "/style.css" in parts.links


def test_the_pages_in_git_are_what_the_builder_writes_from_the_record() -> None:
    before = {p: (SITE / p).read_text() for p in PAGES}
    load_builder().build(ROOT)
    assert {p: (SITE / p).read_text() for p in PAGES} == before
    assert not any("{{" in text for text in before.values())  # every placeholder filled


def test_the_pages_name_the_current_version_from_the_record() -> None:
    record = json.loads((ROOT / "releases" / "released.json").read_text())
    version = ".".join(record["current"].split(".")[:3])  # as people see it: never its fourth number (16 Dec)
    home = (SITE / "index.html").read_text()
    assert f"/get/Friday-{version}.dmg" in home and f"Version {version}" in home
    assert f"Friday {version}" in (SITE / "whats-new.html").read_text()


def test_the_home_page_carries_the_replanning_week_and_no_live_app(site: str) -> None:
    page = fetch(site, "/")[1].decode()
    for part in ('id="board"', 'class="quickadd"', 'role="status"', 'class="pause"', 'class="chapters"', "/week.js"):
        assert part in page, part
    script = fetch(site, "/week.js")[1].decode()
    assert "prefers-reduced-motion" in script and "Replanned" in script  # still for reduced motion; says it replanned
    assert "<iframe" not in page and ":10000" not in page  # the live app was taken out (H130)


def test_sections_hide_for_their_entrance_only_when_scripts_run(site: str) -> None:
    css = fetch(site, "/style.css")[1].decode()
    assert ".js .reveal {" in css and "\n.reveal {" not in css  # without scripts, nothing stays hidden
    assert 'classList.add("js")' in fetch(site, "/")[1].decode()


def test_the_fonts_are_served_from_the_site_with_their_licenses(site: str) -> None:
    css = fetch(site, "/style.css")[1].decode()
    fonts = [part.split(")")[0].strip("\"'") for part in css.split("url(")[1:]]
    assert len(fonts) == 8
    for font in fonts:
        assert fetch(site, font)[0] == 200, font
    for name in ("archivo", "inter", "jetbrains-mono"):
        assert fetch(site, f"/fonts/LICENSE-{name}.txt")[1].startswith(b"Copyright"), name


def test_no_color_gradients_in_the_look() -> None:
    css = (SITE / "style.css").read_text()
    assert "gradient(" not in css  # flat, as the app (preferences: no gradients)


@pytest.mark.parametrize("page", PAGES)
def test_every_page_shows_fridays_own_address_and_no_other(site: str, page: str) -> None:
    text = fetch(site, "/" + page)[1].decode()
    assert f'href="mailto:{SUPPORT}"' in text
    assert set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", text)) <= {SUPPORT}  # no personal address anywhere


def test_search_engines_name_the_site_friday_with_its_icon() -> None:
    """H181 (11 Nov: "the google search doesn't have a logo and i just want the name to be Friday"): the home page's
    title is Friday, its structured data names the site Friday with the icon as its logo, and the icons it links are
    at sizes Google shows (a multiple of 48 pixels square)."""
    home = (SITE / "index.html").read_text()
    assert "<title>Friday</title>" in home
    data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', home, re.S)[1])
    names = {node["@type"]: node for node in data["@graph"]}
    assert names["WebSite"]["name"] == "Friday" and names["Organization"]["logo"].endswith("/images/icon.png")
    for size in re.findall(r'rel="icon" type="image/png" sizes="(\d+)x\1"', home):
        assert int(size) % 48 == 0, size
        assert (SITE / "images" / f"icon-{size}.png").exists()


def test_slacks_return_page_forwards_only_to_this_mac() -> None:
    """H182: Slack's sign-in comes back to an https page that sends the browser on to Friday on the person's own Mac
    (127.0.0.1 at the port in `state`), never anywhere else, and isn't listed by search engines."""
    page, script = (SITE / "slack-signin.html").read_text(), (SITE / "slack-signin.js").read_text()
    assert '<script src="/slack-signin.js">' in page and 'name="robots" content="noindex"' in page
    assert re.findall(r"https?://[^\"' )]+", script) == ["http://127.0.0.1:"]
    assert "/^\\d{4,5}$/" in script and "location.replace" in script


@pytest.mark.parametrize("page", PAGES)
def test_every_page_names_its_https_address(site: str, page: str) -> None:
    """H184: Google had the home page at http://, which the site also answered; each page names its own https address
    (the home page as the site's root), and only that one."""
    want = "https://friday-scheduler.com/" + ("" if page == "index.html" else page)
    assert parsed(site, page).canonical == [want]


def test_the_home_page_offers_the_week_as_its_picture() -> None:
    """H184 (13 Nov: "have there be a nice picture - not nothingg"): the week is the picture offered beside the result
    (Open Graph, the page's structured data), at its true size, and large previews are allowed; the icon stays the
    logo (H181)."""
    home = (SITE / "index.html").read_text()
    meta = dict(re.findall(r'<meta (?:property|name)="([^"]+)" content="([^"]*)">', home))
    assert meta["og:image"] == "https://friday-scheduler.com/images/week.jpg"
    week = (SITE / "images" / "week.jpg").read_bytes()
    found = re.search(rb"\xff[\xc0\xc2]..\x08(..)(..)", week, re.S)  # a JPEG's frame header: height, then width
    assert found and (int(meta["og:image:width"]), int(meta["og:image:height"])) == (
        int.from_bytes(found[2], "big"),
        int.from_bytes(found[1], "big"),
    )
    assert "max-image-preview:large" in meta["robots"] and meta["twitter:card"] == "summary_large_image"
    assert len(meta["og:image:alt"]) > 20
    data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', home, re.S)[1])
    nodes = {node["@type"]: node for node in data["@graph"]}
    assert nodes["WebPage"]["primaryImageOfPage"] == meta["og:image"]
    assert nodes["Organization"]["logo"].endswith("/images/icon.png")


def test_google_calendar_and_gmail_are_not_called_coming() -> None:
    """H186: they're in the download (Google's calendars through the Mac's Internet Accounts, Gmail with an app
    password), so no page says they're coming, and the FAQ says how."""
    for page in PAGES:
        text = (SITE / page).read_text()
        assert "coming to the download" not in text and "once they're in the download" not in text, page
    home = (SITE / "index.html").read_text()
    answer = re.search(r"Does it work with Google Calendar\?</summary><p>(.*?)</p>", home)[1]
    assert answer.startswith("Yes.") and "Internet Accounts" in answer and "app password" in answer


def test_privacy_and_the_terms_say_what_the_update_check_sends_and_the_code_sends_that() -> None:
    """H187: both pages say the check sends the version you have (and the address any request shows, which Cloudflare
    sees too), and the updater's request carries exactly that version."""
    privacy = (SITE / "privacy.html").read_text()
    update = re.search(r"<b>Looking for updates\.</b>(.*?)</li>", privacy, re.S)[1]
    assert "which version of Friday you have" in update and "Cloudflare" in update
    assert "sends nothing about you or your data;" not in update
    terms = (ROOT / "TERMS.md").read_text()
    assert "which version of Friday you have" in terms and "Cloudflare" in terms
    spec = importlib.util.spec_from_file_location("updates", ROOT / "src" / "friday" / "sync" / "updates.py")
    assert spec and spec.loader
    updates = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(updates)
    assert updates.asking("https://friday-scheduler.com/updates.json", "0.4.1").get_header("User-agent") == (
        "Friday/0.4.1 (Mac)"
    )


def test_privacy_says_what_joining_as_a_test_user_sends_and_the_code_sends_that() -> None:
    """H235: joining by invite sends the Mac's name and system once; each look then sends a key for this Mac."""
    privacy = " ".join((SITE / "privacy.html").read_text().split())
    said = re.search(r"<b>Test users\.</b>(.*?)</li>", privacy)[1]
    assert "your Mac's name and its system version, once" in said and "sends a key for this Mac" in said
    assert "can't be turned back into it" in said
    spec = importlib.util.spec_from_file_location("updates", ROOT / "src" / "friday" / "sync" / "updates.py")
    assert spec and spec.loader
    updates = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(updates)
    keyed = updates.asking("https://friday-scheduler.com/updates.json", "0.6.4", test_key="k" * 43)
    assert keyed.get_header("X-friday-test-key") == "k" * 43 and keyed.get_header("X-friday-test-user") is None
    commands = (ROOT / "src" / "friday" / "commands" / "updates.py").read_text()
    sent = re.search(r"def this_device\(\) -> dict:(.*?)\n\n\n", commands, re.S)[1]
    assert re.search(r'return \{"name": name, "system": ', sent)  # the name and system, nothing else


def test_whats_new_download_is_matched_to_the_computer_like_the_home_page() -> None:
    """H189: the current version's Download on What's new is a [data-download] with its note, and the page runs the
    same download.js as the home page; older versions have no download."""
    page = (SITE / "whats-new.html").read_text()
    assert page.count("data-download>Download</a>") == 1 and page.count("data-download-other hidden") == 1
    assert re.search(r'<script src="/download\.js"( data-linux)?></script>', page)  # with it once Linux is out
    current = re.search(r'<div class="version" id="([^"]+)">', page)[1]  # newest first
    assert f'href="/get/Friday-{current}.dmg" download data-download>' in page


HARNESS = r"""
// download.js in a made-up browser: argv[2] is the visitor (JSON), the result the buttons and notes as left.
const visitor = JSON.parse(process.argv[2]);
function el(attrs, text) {
  return { attrs: Object.assign({}, attrs), textContent: text, hidden: "hidden" in attrs, innerHTML: "",
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }, setAttribute(k, v) { this.attrs[k] = v; },
    removeAttribute(k) { delete this.attrs[k]; } };
}
const buttons = [el({ href: "/get/Friday-0.4.1.dmg", download: "" }, "Download for Mac"),
                 el({ href: "/get/Friday-0.4.1.dmg", download: "" }, "Download")];
const notes = [el({ hidden: "" }, "")], macOnly = [el({}, "")];
const all = { "[data-download]": buttons, "[data-download-other]": notes, "[data-mac-only]": macOnly };
global.document = { querySelector: (q) => (all[q] || [])[0] || null, querySelectorAll: (q) => all[q] || [] };
const nav = { platform: visitor.platform, userAgent: visitor.agent, maxTouchPoints: visitor.touch || 0 };
if (visitor.arch !== undefined) nav.userAgentData = { platform: visitor.uaPlatform || "macOS",
  getHighEntropyValues: async () => (visitor.arch === null ? {} : { architecture: visitor.arch }) };
Object.defineProperty(global, "navigator", { value: nav, configurable: true });
require(process.argv[3]);
setTimeout(() => console.log(JSON.stringify({
  buttons: buttons.map((b) => ({ text: b.textContent, href: b.getAttribute("href"),
    off: b.getAttribute("aria-disabled") })),
  note: notes[0].hidden ? null : notes[0].innerHTML, macOnlyHidden: macOnly[0].hidden })), 20);
"""

MAC_SAFARI = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/18.0 Safari/605.1.15"
MAC_CHROME = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"


def visit(tmp_path: Path, **visitor: object) -> dict:
    if not shutil.which("node"):
        pytest.skip("node isn't installed")
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS)
    script = tmp_path / "download.cjs"
    script.write_text((SITE / "download.js").read_text())
    run = subprocess.run(
        ["node", str(harness), json.dumps(visitor), str(script)], capture_output=True, text=True, check=True
    )
    return json.loads(run.stdout)


@pytest.mark.parametrize("arch", ["arm", None])
def test_an_apple_silicon_mac_or_one_that_does_not_say_keeps_the_download(tmp_path: Path, arch: str | None) -> None:
    for seen in (
        visit(tmp_path, platform="MacIntel", agent=MAC_CHROME, arch=arch),
        visit(tmp_path, platform="MacIntel", agent=MAC_SAFARI),
    ):  # Safari: no userAgentData
        assert all(b["href"] == "/get/Friday-0.4.1.dmg" and b["off"] is None for b in seen["buttons"])
        assert seen["note"] is None and seen["macOnlyHidden"] is False


def test_an_intel_mac_that_says_so_is_told_friday_needs_apple_silicon(tmp_path: Path) -> None:
    """H188: Chrome and Edge tell the chip ("x86" on Intel): the buttons say Friday needs an Apple silicon Mac, the
    note says why and still offers the file, and the Mac-only parts (the Terminal line) stay."""
    seen = visit(tmp_path, platform="MacIntel", agent=MAC_CHROME, arch="x86")
    assert {b["text"] for b in seen["buttons"]} == {"Friday needs an Apple silicon Mac"}
    assert all(b["href"] is None and b["off"] == "true" for b in seen["buttons"])
    assert "Intel chip" in seen["note"] and "Apple silicon (M1 or later)" in seen["note"]
    assert 'href="/get/Friday-0.4.1.dmg" download>Download anyway</a>' in seen["note"]
    assert seen["macOnlyHidden"] is False


@pytest.mark.parametrize(
    ("platform", "agent", "touch", "label"),
    [
        ("iPhone", "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)", 5, "Friday is a Mac app"),
        ("MacIntel", MAC_SAFARI, 5, "Friday is a Mac app"),  # an iPad asks for the desktop site
        ("Win32", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130.0", 0, "Friday is for Mac for now"),
        ("Linux x86_64", "Mozilla/5.0 (X11; Linux x86_64) Firefox/131.0", 0, "Friday is for Mac for now"),
    ],
)
def test_other_computers_are_told_friday_is_for_mac(
    tmp_path: Path, platform: str, agent: str, touch: int, label: str
) -> None:
    seen = visit(tmp_path, platform=platform, agent=agent, touch=touch)
    assert {b["text"] for b in seen["buttons"]} == {label} and all(b["href"] is None for b in seen["buttons"])
    assert "Download for Mac anyway</a>" in seen["note"] and seen["macOnlyHidden"] is True


def test_features_and_help_say_what_0_4_1_brings() -> None:
    """H192–H194 (14 Nov): Features says Reminders' lists can be chosen, and that times can be on a 24-hour clock and
    what's due sits under each date; Help says a list switched off leaves the plan and comes back."""
    features, help_ = (SITE / "features.html").read_text(), (SITE / "help.html").read_text()
    assert "choose\n    which lists come in" in features or "choose which lists come in" in " ".join(features.split())
    assert "<b>Your clock:</b> times in 12-hour or 24-hour" in features
    assert "<b>What's due, under each date:</b>" in features
    assert "its to-dos leave your plan" in " ".join(help_.split()) and "come back if you switch it on" in help_


def test_features_and_help_say_rules_change_in_place_and_done_with_work_ends_the_night() -> None:
    """H196–H198 (14 Nov): Features says a rule changes where it stands and a broken one says when and why, and that
    Done with work ends the night's work; Help says the pencil changes a rule and what "Violated on" and Why? mean."""
    features, help_ = (" ".join((SITE / name).read_text().split()) for name in ("features.html", "help.html"))
    assert (
        "Change a rule where it stands, and when a plan can't keep one, Friday says on which days and why." in features
    )
    # 14 Dec: the Now bar offers Done with work only with sleep tracking on (web/src/now/Dock.tsx, SleepTap)
    assert (
        "<b>Done with work:</b> with sleep tracking on, one tap ends your day's work, and nothing more is planned that"
        " night." in features
    )
    assert (
        'The pencil beside a rule changes it and keeps its place. A rule the plan couldn\'t keep says "Violated on"'
        in help_
    )
    assert "Why? says what needed those hours." in help_


def test_features_and_help_say_what_0_4_2_brings() -> None:
    """H202–H204 (15 Nov): Features says all-day events come in and a heavy week can be lightened; Help says a project
    can be saved as a template and a saved one removed with its ✕."""
    features, help_ = (" ".join((SITE / name).read_text().split()) for name in ("features.html", "help.html"))
    assert "<b>All-day events too:</b> holidays and your own all-day plans show at the top of each day" in features
    assert "an all-day homework entry becomes a to-do due that day." in features
    assert "<b>Lighten a heavy week.</b> When a week holds more than usual, Friday offers work" in features
    assert "can move later without being late, each tried first and undoable." in features
    assert "A project you'll do again can be saved as a template (Save as template on its page)" in help_
    assert "Remove one you saved with the ✕ on its card." in help_


def test_search_engines_get_a_sitemap_of_the_pages_meant_to_be_found() -> None:
    """15 Nov: Search Console counted a page "HTTPS not evaluated" and the site had no sitemap, so Google found pages
    on its own. The sitemap lists every page at its https address but the contact form's answers, which say noindex;
    robots.txt says where it is."""
    listed = re.findall(r"<loc>([^<]+)</loc>", (SITE / "sitemap.xml").read_text())
    pages = ("", "contact.html", "features.html", "help.html", "privacy.html", "terms.html", "whats-new.html")
    assert listed == [f"https://friday-scheduler.com/{name}" for name in pages]
    assert "Sitemap: https://friday-scheduler.com/sitemap.xml" in (SITE / "robots.txt").read_text()
    for answer in ("contact-sent.html", "contact-wait.html"):
        assert '<meta name="robots" content="noindex">' in (SITE / answer).read_text()


def test_privacy_says_how_often_friday_looks_for_updates() -> None:
    """H210 (15 Nov): Friday looks once a day and when its window opens (H208), not "once a month"."""
    privacy = " ".join((SITE / "privacy.html").read_text().split())
    assert (
        "Once a day, and when you open Friday's window, it asks this site for the list of Friday's versions" in privacy
    )
    assert "once a month" not in privacy


def test_privacy_says_what_the_terms_say_about_what_leaves_your_mac() -> None:
    """14 Dec, a review: the privacy page said it said the same as the terms' privacy section, but only the page
    named the iPhone app and test users, and neither named the to-do apps, Microsoft, Slack, Tailscale or what the AI
    reads."""
    privacy = " ".join((SITE / "privacy.html").read_text().split())
    terms = " ".join((ROOT / "TERMS.md").read_text().split())
    # 24 Dec, the audit: they aren't the same, and the page said they were. It's the fuller of the two.
    assert "the same as the privacy section" not in privacy
    assert 'the privacy section of <a href="/terms.html">Friday\'s terms</a> is a shorter one' in privacy
    for said in (
        "which version of Friday you have",
        "system version",
        "can't be turned back into it",
        "Meta's Muse",
        "each new email's text",
        "the documents you upload",
        "Microsoft To Do",
        "GitHub is only read",
        "never sends, moves or deletes anything there",
        "Slack's sign-in comes back through a page on",
        'the "Friday" calendar',
        "the Inbox's questions",
        "only your Apple Account can read",
        "Tailscale",
    ):
        assert said in privacy and said in terms, said
    # 24 Dec: what goes to an AI unasked, in both
    assert "without you asking" in privacy and "without you asking" in terms
    assert "If you choose None, no AI gets anything" in terms


def test_the_pages_say_what_needs_an_ai() -> None:
    """14 Dec, a review: the FAQ, Help, Features and the README said everything but asking in words works without an
    AI, while mail, uploaded syllabi and Slack's mentions wait unread without one."""
    assert "so this waits unread" in (ROOT / "src" / "friday" / "commands" / "fetching.py").read_text()
    for page in ("index.html", "help.html", "features.html"):
        text = " ".join((SITE / page).read_text().split())
        for wrong in ("An AI only adds", "everything works except asking in words", "Friday works fully without one"):
            assert wrong not in text, (page, wrong)
        assert re.search(r"mail, syllabi and Slack", text), page
    assert "without one, everything else works" not in " ".join((ROOT / "README.md").read_text().split())


# 24 Dec, the audit: the privacy page said an AI gets "what you ask it" and what it reads for you, "if you connect" one.
# Friday also sends it the names, times and places of your events on its own, every minute there are new ones. The same
# day, the user's answer: Friday no longer uses Claude Code because it's there; it asks none until you choose one.


def said_on(page: str) -> str:
    """A page's words, as read."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", (SITE / page).read_text())).split()).replace(" ,", ",")


def test_privacy_says_what_friday_reads_of_an_assignments_instructions() -> None:
    """24 Dec, change 7: Friday reads them in Canvas, and in a school's calendar link, to count the work they ask for.
    tests/integrations/test_instructions_stay_here.py checks that they go nowhere, as the page says."""
    page = said_on("privacy.html")
    for said in ("to count how much work it is", "with no AI, and only the count is kept",
                 "aren't saved, or sent to your AI, to us or to anyone else"):  # fmt: skip
        assert said in page, said
    assert 'href="/privacy.html#instructions"' in (SITE / "help.html").read_text()
    assert 'id="instructions"' in (SITE / "privacy.html").read_text()


# Every place Friday asks an AI, and the page's words for it. A new one belongs on the page first.
ASKS = {
    "commands/suggesting.py": "To sort your events",
    "commands/rating.py": "To know which events you could skip",
    "commands/fetching.py": "the documents you upload",
    "commands/claude.py": "What you ask it",
    "commands/inbox.py": "Ask AI to read this",
    "commands/ai.py": None,  # Settings' own check: the word "Ping"
}


def test_every_time_friday_asks_an_ai_is_on_the_privacy_page() -> None:
    code = ROOT / "src" / "friday"
    asks = {str(p.relative_to(code)) for p in code.rglob("*.py") if re.search(r"\bllm\.client\(", p.read_text())}
    assert asks == set(ASKS), "say it on pages/privacy.html, then here"
    assert '"Ping"' in (code / "commands" / "ai.py").read_text()
    page = said_on("privacy.html")
    assert not [words for words in ASKS.values() if words and words not in page]


def test_the_privacy_page_names_what_the_ai_gets_of_your_plan() -> None:
    """What's sent, read off the code, and the page's words for each part."""
    code = ROOT / "src" / "friday"
    page = said_on("privacy.html").split("What your AI gets, and when")[1].split("This site")[0]
    asked = (
        (code / "commands" / "claude.py")
        .read_text()
        .split('return "Context:\\n" + json.dumps(')[1]
        .split("\n    )\n")[0]
    )
    sent = {
        "now": "the date and time", "weekday": "the date and time", "today": "the date and time", "tags": "your tags",
        "kinds": "your kinds of work", "tasks": "80 of your open to-dos (title, due date and kind)",
        "events": "your events from yesterday to two weeks ahead (title, times and place)",
        "repeating": "everything that repeats", "notes": "Your notes about you",
    }  # fmt: skip
    assert set(re.findall(r'"(\w+)": ', asked)) == set(sent)
    assert "LIMIT 80" in (code / "commands" / "claude.py").read_text()
    sorted_by = re.search(r"return \{(\"title\": e\.summary.*)\}", (code / "ingest" / "sort.py").read_text())
    assert sorted_by and re.findall(r'"(\w+)":', sorted_by[1]) == ["title", "calendar", "when", "repeats"]
    told = (code / "ingest" / "rating.py").read_text()
    assert "its calendar, place, sender, the event it's most like" in told and "examples" in told
    for words in (
        *sent.values(),
        "its title, its calendar's name, its day and times, and whether it repeats",
        "its title, its calendar, its place, the event of yours it's most like and, for one from your mail, the part "
        "of the sender's address after the @",
        "the names of your categories, each with up to three of your event titles",
        "each event in the next two weeks, those you typed in Friday included",
        "each new email's text",
        "Slack messages that mention you",
        "without you asking",
        "asks none until you choose one", "it stays None, even with Claude Code on your Mac, and none of this is sent",
        "If your Friday already used Claude Code before it had None to choose, it goes on using it",
        "on your own Mac keeps all of it on your Mac",
        "To send nothing, choose None under AI",
    ):  # fmt: skip
        assert words in page, words


def test_the_other_pages_agree_with_the_privacy_page_about_the_ai() -> None:
    for page in ("index.html", "features.html", "help.html"):
        text = said_on(page)
        assert "asks none, not even Claude Code on your computer, until you choose one" in text, page
        assert "uses it until you choose another" not in text and "sorts your events by their names" in text, page
        assert 'href="/privacy.html#ai"' in (SITE / page).read_text(), page
        assert "only asking in words and reading your mail" not in text, page
    assert 'id="ai"' in (SITE / "privacy.html").read_text()
    readme = " ".join((ROOT / "README.md").read_text().split())
    assert "asks none, not even Claude Code on your computer, until you choose one" in readme
    assert "sorts your events by their names" in readme
    assert "Without an AI, none of this is sent" not in said_on("privacy.html")
    assert "leave the key empty" not in said_on("privacy.html")  # how you had to say None before there was one
    # Friday's own default: none
    llm = (ROOT / "src" / "friday" / "core").rglob("*.py")
    assert any(re.search(r"class LlmSettings.*?provider: .*?= \"none\"", p.read_text(), re.S) for p in llm)


def test_the_walk_is_described_by_the_questions_it_asks() -> None:
    """14 Dec, a review: the home page and Help said the first walk asks when you eat and when you're in class or at
    work; it asks neither (web/src/dialogs/Setup.tsx)."""
    setup = (ROOT / "web" / "src" / "dialogs" / "Setup.tsx").read_text()
    asked = re.findall(r"title: \(\) => [`\"]([^`\"]+)", setup)
    assert "When do you usually get up?" in asked and "How long can you work in one go?" in asked
    assert not [q for q in asked if re.search(r"\beat|\bmeal|\blunch|\bdinner", q, re.I)]
    for page in ("index.html", "help.html"):
        text = " ".join((SITE / page).read_text().split())
        assert "when you eat" not in text and "how long you can focus" in text, page


def test_the_faq_asks_about_the_iphone_app_and_the_other_systems() -> None:
    """H212 (15 Nov, a client: "iphone" → "mobile", phones in general, not Apple's alone), until there was an app for
    one phone and not the other (22 Dec: the app for everyone)."""
    home = (SITE / "index.html").read_text()
    assert "<summary>Is there an iPhone app?</summary><p>Yes." in home
    assert re.search(r"<summary>Is there a Windows,? (Linux )?or Android version\?</summary>", home)


# 23 Nov: Google showed Friday's icon small and blurry inside a white ring (Canva's filled its circle): the icons were
# the Mac app icon, a rounded square in a transparent margin. They're full-bleed now (scripts/make_favicons.py).
def corner_alpha(png: bytes) -> int:
    """The top-left pixel's alpha in an 8-bit RGBA PNG (its first pixel needs no unfiltering: nothing left or above)."""
    import struct
    import zlib

    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    at, idat, color = 8, b"", None
    while at < len(png):
        size, kind = struct.unpack(">I4s", png[at : at + 8])
        chunk = png[at + 8 : at + 8 + size]
        if kind == b"IHDR":
            color = chunk[9]
        if kind == b"IDAT":
            idat += chunk
        at += 12 + size
    assert color == 6, "RGBA"
    return zlib.decompress(idat)[1 + 3]


def test_the_icons_fill_their_square_for_search_results() -> None:
    images = SITE / "images"
    for size in (48, 96, 180, 192, 512):
        png = (images / f"icon-{size}.png").read_bytes()
        assert int.from_bytes(png[16:20], "big") == size
        assert corner_alpha(png) == 255, f"icon-{size}.png has a see-through corner"
    assert (SITE / "favicon.ico").is_file()
    for page in ("index.html", "help.html", "features.html", "privacy.html", "whats-new.html"):
        text = (SITE / page).read_text()
        assert 'href="/favicon.ico"' in text and "/images/icon-96.png" in text and "/images/icon-180.png" in text


def test_no_page_says_friday_never_notifies() -> None:
    """Notifications came back on 17 Dec, and the site still said "No notifications" (22 Dec)."""
    for page in SITE.glob("*.html"):
        text = " ".join(page.read_text().split()).lower()
        for old in ("no notifications", "never with a notification", "without notifications"):
            assert old not in text, (page.name, old)
    readme = (ROOT / "README.md").read_text()
    assert "No notifications" not in readme and "TestFlight" not in readme


def test_the_iphone_app_is_shown_with_what_it_does_now() -> None:
    features = " ".join((SITE / "features.html").read_text().split())
    for part in ("Your timer on the Lock Screen", "<b>Widgets:</b>", "<b>Alerts:</b>"):
        assert part in features, part


def test_an_address_with_nothing_there_has_a_page_with_a_way_home(site: str) -> None:
    """23 Dec, the audit: a mistyped address showed {"detail":"Not Found"}. The site's server answers with this page,
    whatever the address, so what it links and loads is named from the root."""
    parts = parsed(site, "404.html")
    main = (SITE / "404.html").read_text().split("<main")[1].split("</main>")[0]
    assert 'href="/"' in main and 'href="/help.html"' in main
    named = [*parts.links, *parts.scripts, *(i["src"] or "" for i in parts.images)]
    assert all(link.startswith(("/", "https://", "mailto:", "#")) for link in named), named
    assert '<meta name="robots" content="noindex">' in (SITE / "404.html").read_text()
    assert "404" not in (SITE / "sitemap.xml").read_text()


def test_privacy_says_a_test_users_friday_looks_every_hour() -> None:
    """23 Dec, the audit: it said once a day of everyone's, and only that each look of a test user's sends a key."""
    page = " ".join((SITE / "privacy.html").read_text().split())
    theirs = page.split("<b>Test users.</b>")[1].split("</li>")[0]
    assert "while you're one, Friday looks every hour, and each look sends a key for this Mac" in theirs
    assert "Once a day, and when you open Friday's window" in page.split("<b>Looking for updates.</b>")[1]  # everyone's
    code = (ROOT / "src" / "friday" / "commands" / "updates.py").read_text()
    assert "every = HOUR_MIN if test_code(conn, user_id) or test_key(conn, user_id) else DAY_MIN" in code
