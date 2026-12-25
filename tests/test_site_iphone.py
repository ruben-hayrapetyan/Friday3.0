"""The site's pages about Friday for iPhone (15 Dec, the user: "build it, unpublished", for the launch to everyone):
where they send you, Apple's badge as Apple's terms allow it, and the facts they state the same as the app's own
(the user, 23 Nov: words must not contradict). Built from pages/ by build_pages.py, as the hub builds them."""

import hashlib
import re
from pathlib import Path

import pytest

import build_pages
from friday.commands import phones

ROOT = Path(__file__).resolve().parent.parent
BADGE = ROOT / "site" / "images" / "app-store-badge.svg"
# Apple's "Download on the App Store" badge (black, US English) as developer.apple.com gives it, 15 Dec: never changed
BADGE_SHA256 = "a26fc5b38380272c92e9019a2eb8b45542a66814b3e2b203772db8904b9fb99f"
BADGE_LINK = re.compile(r'<a class="badge" href="([^"]+)"><img src="/images/app-store-badge.svg"[^>]*height="(\d+)"')


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """Every page as the hub's Release builds it, in a copy of the repo's pages."""
    root = tmp_path_factory.mktemp("site")
    for part in ("pages", "releases"):
        (root / part).mkdir()
        for f in (ROOT / part).iterdir():
            if f.is_file():
                (root / part / f.name).write_bytes(f.read_bytes())
    (root / build_pages.TERMS).write_text((ROOT / build_pages.TERMS).read_text())
    (root / "site").mkdir()
    build_pages.build(root)
    return {f.name: f.read_text() for f in (root / "site").glob("*.html")}


def test_the_site_and_the_mac_app_send_you_to_the_same_app_store_page() -> None:
    assert phones.iphone_app_url() == build_pages.IPHONE_APP
    assert re.fullmatch(r"https://apps\.apple\.com/app/id[0-9]+", build_pages.IPHONE_APP), build_pages.IPHONE_APP


def test_every_link_to_the_app_store_is_friday_for_iphones_page(built: dict[str, str]) -> None:
    store = re.compile(r'href="(https://apps\.apple[^"]*)"')
    links = {(name, href) for name, text in built.items() for href in store.findall(text)}
    assert {name for name, _ in links} >= {"index.html", "features.html", "help.html"}
    assert {href for _, href in links} == {build_pages.IPHONE_APP}
    assert not any("{{" in text for text in built.values()), "a placeholder left unfilled"


def test_apples_badge_as_apple_made_it_once_a_page_at_least_40px_linked_to_the_app(built: dict[str, str]) -> None:
    """Apple's terms for the badge: only its own artwork, unchanged; one badge per layout; 40px tall at the least;
    linked to the app's App Store page."""
    assert hashlib.sha256(BADGE.read_bytes()).hexdigest() == BADGE_SHA256
    for name, text in built.items():
        badges = BADGE_LINK.findall(text)
        assert len(badges) == text.count("app-store-badge.svg") <= 1, name
        for href, height in badges:
            assert href == build_pages.IPHONE_APP and int(height) >= 40, (name, href, height)
    css = (ROOT / "site" / "style.css").read_text()
    assert int(re.search(r"\.badge img \{ height: (\d+)px", css)[1]) >= 40  # type: ignore[index]


def test_apples_credit_line_is_on_every_page(built: dict[str, str]) -> None:
    for name, text in built.items():
        if "</footer>" in text:
            assert build_pages.APPLE_CREDIT in text, name
    assert "the Apple logo" in build_pages.APPLE_CREDIT and "App Store is a service mark" in build_pages.APPLE_CREDIT


def test_the_site_says_of_the_iphone_app_what_the_app_does(built: dict[str, str]) -> None:
    """The iOS it needs is the app's own; the words Settings → Phone says once linked are the Mac app's; and no page
    still says there's no mobile version."""
    target = re.search(r'iOS: "(\d+)\.0"', (ROOT / "iPhone" / "project.yml").read_text())[1]  # type: ignore[index]
    pages = "\n".join(built.values())
    assert f"iOS {target} or later" in pages
    assert set(re.findall(r"iOS (\d+)", pages)) == {target}
    assert "`Linked through iCloud" in (ROOT / "web" / "src" / "settings" / "Phone.tsx").read_text()
    assert '"Linked through iCloud"' in built["help.html"]
    faq = built["index.html"]
    assert "Is there an iPhone app?" in faq and "mobile version" not in faq


def test_every_picture_and_recording_a_page_names_is_there(built: dict[str, str]) -> None:
    """The pages' own images, recordings and their stills, and stylesheets and scripts, as the site serves them from
    site/ (the disk image under /get/ is the hub's)."""
    missing = sorted(
        {
            (name, ref)
            for name, text in built.items()
            for ref in re.findall(r'(?:src|poster|href)="(/[^"#?]*)', text)
            if ref != "/" and not ref.startswith("/get/") and not (ROOT / "site" / ref.lstrip("/")).is_file()
        }
    )
    assert missing == []


def test_each_feature_is_shown_beside_its_words_in_a_light_recording(built: dict[str, str]) -> None:
    """The Features page (15 Dec, the user: "graphics/gifs for features"): one picture or recording per section, each
    with a caption; a recording loops silently from its still and stays small, and plays only when in view (site.js)."""
    page = built["features.html"]
    spreads = page.split('<section class="spread">')[1:]
    assert len(spreads) == page.count("<h2") >= 8
    for spread in spreads:
        assert spread.count('<figure class="shot') == 1 and "<figcaption>" in spread, spread[:80]
    for video in re.findall(r"<video [^>]*>", page):
        looping = ("muted", "loop", "playsinline", 'preload="none"', "data-loop", "poster=")
        assert all(a in video for a in looping), video
        clip = ROOT / "site" / re.search(r'src="/([^"]+)"', video)[1]  # type: ignore[index]
        assert clip.stat().st_size < 600_000, clip.name
    assert "video[data-loop]" in (ROOT / "site" / "site.js").read_text()


def test_wherever_the_site_says_fridays_code_is_open_it_links_to_it(built: dict[str, str]) -> None:
    """16 Dec, the user: "is there an approporiate place to add the github on the website": the words that say the code
    is open to read are the link to it, in every page's footer, the home page's facts and questions, and Privacy."""
    assert re.fullmatch(r"https://github\.com/ruben-hayrapetyan/Friday3\.0", build_pages.CODE)
    said = re.compile(r"code (?:is )?open to read|open to read")
    for name, text in built.items():
        for found in said.finditer(text):
            before = text[: found.start()]
            opened, closed = before.rfind("<a "), before.rfind("</a>")
            assert opened > closed, f"{name}: '{text[found.start() - 60 : found.end()]}' isn't a link"
            assert f'href="{build_pages.CODE}"' in before[opened:], f"{name}: links elsewhere: {before[opened:][:90]}"
    footer = f'<a class="code" href="{build_pages.CODE}">its code open to read on GitHub</a>'
    assert all(footer in text for text in built.values()), [n for n, t in built.items() if footer not in t]
    assert {name for name, text in built.items() if text.count(build_pages.CODE) > 1} >= {"index.html", "privacy.html"}
