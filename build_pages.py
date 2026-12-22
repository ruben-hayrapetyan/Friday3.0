"""Writes the site's pages into site/ from pages/*.html (a title and description, ---, then the body): each wrapped
in the site's header and footer, except one marked `wrap: no` (the home page, a whole document of its own).

The current version (releases/released.json, written by the hub's Release and Roll back) fills
{{version}}, {{dmg}} and {{size}} in every page, and {{versions}} becomes What's new: every offered version's
notes, newest first (H142). When it has a Linux download (22 Dec), {{deb}}, {{rpm}} and {{linux_size}} are its own, and
what's between {{#linux}} and {{/linux}} stays; when it hasn't, what's between {{^linux}} and {{/linux}} does. Run after
editing a page; the hub runs it at every Release."""

import html
import json
import re
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
SECTIONS = (("new", "New"), ("changed", "Changed"), ("fixed", "Fixed"))


class notes_:  # noqa: N801  A version's notes as the hub shows them (the admin repo's friday_hub/notes.py; its tests
    # check the two say the same), kept here so the public site builds without the admin code.
    @staticmethod
    def sections_html(notes: dict, heading: str = "h3") -> str:
        """The summary, then each section that has lines, as the popup and What's new show them."""
        parts = [f'<p class="summary">{html.escape(notes["summary"])}</p>']
        for key, title in SECTIONS:
            if notes.get(key):
                items = "".join(f"<li>{html.escape(line)}</li>" for line in notes[key])
                parts.append(f"<{heading}>{title}</{heading}><ul>{items}</ul>")
        return "\n".join(parts)

    @staticmethod
    def long_date(day: str) -> str:
        """2026-11-06 as November 6, 2026: US order, as the app writes dates (the user, 13 Dec)."""
        when = date.fromisoformat(day)
        return f"{when:%B} {when.day}, {when.year}"

    @staticmethod
    def megabytes(size: int) -> str:
        return f"{round(size / 1_000_000)} MB"


NAV = [
    ("features.html", "Features"),
    ("help.html", "Help"),
    ("whats-new.html", "What's new"),
    ("privacy.html", "Privacy"),
    ("contact.html", "Contact"),
]


# Friday for iPhone's page on the App Store, filled in for {{iphone_app}}: the Mac app's Settings → Phone links to the
# same page (src/friday/commands/phones.py iphone_app_url; tests/test_site_iphone.py keeps the two the same).
IPHONE_APP = "https://apps.apple.com/app/id6846520990"
# Friday's code, where the site says it's open to read (16 Dec, the user: "is there an approporiate place to add the
# github on the website"): filled in for {{code}}
CODE = "https://github.com/ruben-hayrapetyan/Friday3.0"
# the footer's line, its words the link (pages/index.html, a whole page of its own, has the same)
TAGLINE = f'<span>Friday · free, <a class="code" href="{CODE}">its code open to read on GitHub</a></span>'
# Apple's credit line, once on the site wherever its legal notices are (the App Store badge's terms: credit Apple and
# the Apple logo, and each Apple trademark the pages name)
APPLE_CREDIT = (
    "Apple, the Apple logo, iPhone, Mac, iCloud and macOS are trademarks of Apple Inc., registered in the U.S. and "
    "other countries. App Store is a service mark of Apple Inc., registered in the U.S. and other countries."
)

FOOT = [*NAV, ("terms.html", "Terms")]  # the terms in the footer only: the header stays lean (H176)
TERMS = (
    "TERMS.md"  # the app's own terms (tests/commands/test_terms.py keeps it the same), so the two never differ (C71)
)


def page(name: str, title: str, description: str, body: str, robots: str | None = None) -> str:
    links = "\n    ".join(
        f'<a href="/{href}"{' aria-current="page"' if href == name else ""}>{label}</a>' for href, label in NAV
    )
    foot = "\n  ".join(f'<a href="/{href}">{label}</a>' for href, label in FOOT)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(description)}">
<link rel="canonical" href="https://friday-scheduler.com/{name}">{
        f'''
<meta name="robots" content="{html.escape(robots)}">'''
        if robots
        else ""
    }
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" type="image/png" sizes="48x48" href="/images/icon-48.png">
<link rel="icon" type="image/png" sizes="96x96" href="/images/icon-96.png">
<link rel="icon" type="image/png" sizes="192x192" href="/images/icon-192.png">
<link rel="apple-touch-icon" href="/images/icon-180.png">
<link rel="stylesheet" href="/style.css">
</head>
<body>
<header class="site"><div class="wrap">
  <a class="mark" href="/"><img src="/images/icon.png" alt="" width="28" height="28">Friday</a>
  <nav class="pages" aria-label="Pages">
    {links}
  </nav>
  <a class="button small" href="/#get">Download</a>
</div></header>

<main class="page"><div class="wrap">
{body.strip()}
</div></main>

<footer class="site"><div class="wrap">
  <span class="spacer"><img src="/images/icon.png" alt="" width="18" height="18">{TAGLINE}</span>
  {foot}
  <a href="mailto:friday_support@friday-scheduler.com">friday_support@friday-scheduler.com</a>
  <p class="credit">{APPLE_CREDIT}</p>
</div></footer>
<script src="/download.js"></script>
<script src="/site.js"></script>
</body>
</html>
"""


def offered(record: dict) -> list[dict]:
    top = tuple(int(p) for p in record["current"].split("."))
    found = [v for v in record["versions"] if tuple(int(p) for p in v["version"].split(".")) <= top]
    return sorted(found, key=lambda v: tuple(int(p) for p in v["version"].split(".")), reverse=True)


def seen(version: str) -> str:
    """Everyone's version as people see it (16 Dec: its last number, .0, says whose line it is, and nobody sees it)."""
    parts = version.split(".")
    return ".".join(parts[:3]) if len(parts) == 4 else version


def versions(record: dict) -> str:
    """What's new: each offered version's notes; the current one with its download."""
    parts = []
    for v in offered(record):
        name = html.escape(seen(v["version"]))
        current = v["version"] == record["current"]  # its download, matched to the computer like the home page's (H189)
        download = f' · <a href="/get/Friday-{name}.dmg" download data-download>Download</a>' if current else ""
        other = '\n  <p class="other" data-download-other hidden></p>' if current else ""
        parts.append(f"""<div class="version" id="{name}">
  <h2>Friday {name}</h2>
  <p class="when">{notes_.long_date(v["released"])}{download}</p>{other}
{notes_.sections_html(v["notes"])}
</div>""")
    return "\n\n".join(parts)


INLINE = re.compile(r"\*\*([^*]+)\*\*|`([^`]+)`|&lt;(https?://[^\s&]+)&gt;")


def inline(text: str) -> str:
    """A line of the terms, escaped, with its **bold**, `code` and <links> as HTML."""

    def one(m: re.Match[str]) -> str:
        if m[1]:
            return f"<b>{m[1]}</b>"
        if m[2]:
            return f"<code>{m[2]}</code>"
        here = m[3].removeprefix("https://friday-scheduler.com")  # the site's own pages, linked as its own
        return f'<a href="{here or "/"}">{m[3]}</a>'

    return INLINE.sub(one, html.escape(text, quote=False))


def terms_html(markdown: str) -> str:
    """The terms' markdown as the site's HTML: the title, the version as a date line, headings, paragraphs, lists.
    "What changed" is for the app's popup, not the page."""
    out, skip = [], False
    for chunk in markdown.split("\n\n"):
        lines = [line for line in chunk.strip().splitlines() if line.strip()]
        if not lines:
            continue
        first = lines[0]
        if first.startswith("## "):
            skip = first == "## What changed"
            if not skip:
                out.append(f"<h2>{inline(first[3:])}</h2>")
        elif skip:
            continue
        elif first.startswith("# "):
            out.append(f"<h1>{inline(first[2:])}</h1>")
        elif first.startswith("Version: "):
            out.append(f'<p class="when">Version of {notes_.long_date(first[9:19])}</p>')  # "2026-11-09.2" is that day
        elif all(line.startswith("- ") for line in lines):
            out.append("<ul>\n" + "\n".join(f"  <li>{inline(line[2:])}</li>" for line in lines) + "\n</ul>")
        else:
            out.append(f"<p>{inline(' '.join(lines))}</p>")
    return "\n".join(out)


WHERE_LINUX = re.compile(r"[ ]*\{\{([#^])linux\}\}\n?(.*?)[ ]*\{\{/linux\}\}\n?", re.DOTALL)
ONLY_LINUX_KNOWS = re.compile(r'(<script src="/download\.js")(></script>)')


def fill(body: str, record: dict, root: Path = HERE) -> str:
    live = next(v for v in record["versions"] if v["version"] == record["current"])
    linux = live.get("linux")
    body = WHERE_LINUX.sub(lambda m: m[2] if (m[1] == "#") == bool(linux) else "", body)
    if linux:
        name = f"/get/Friday-{seen(live['version'])}-linux-x86_64"
        body = (body.replace("{{deb}}", f"{name}.deb").replace("{{rpm}}", f"{name}.rpm")
                .replace("{{linux_size}}", notes_.megabytes(linux["bytes"])))  # fmt: skip
    if "{{terms}}" in body:
        body = body.replace("{{terms}}", terms_html((root / TERMS).read_text()))
    return (body.replace("{{versions}}", versions(record))
            .replace("{{version}}", seen(live["version"]))
            .replace("{{dmg}}", f"/get/Friday-{seen(live['version'])}.dmg")
            .replace("{{size}}", notes_.megabytes(live["bytes"]))
            .replace("{{iphone_app}}", IPHONE_APP)
            .replace("{{code}}", CODE)
            .replace("{{apple_credit}}", APPLE_CREDIT))  # fmt: skip


def build(root: Path = HERE) -> list[str]:
    record = json.loads((root / "releases" / "released.json").read_text())
    linux = next(v for v in record["versions"] if v["version"] == record["current"]).get("linux")
    written: list[str] = []
    listed: list[str] = []
    for source in sorted((root / "pages").glob("*.html")):
        head, body = source.read_text().split("---\n", 1)
        meta = dict(line.split(": ", 1) for line in head.strip().splitlines())
        body = fill(body, record, root)
        text = (body if meta.get("wrap") == "no" else
                page(source.name, meta["title"], meta["description"], body, meta.get("robots")))  # fmt: skip
        if linux:  # download.js then offers a visitor on Linux Friday for Linux
            text = ONLY_LINUX_KNOWS.sub(r"\1 data-linux\2", text)
        (root / "site" / source.name).write_text(text)
        written.append(source.name)
        if "noindex" not in meta.get("robots", ""):
            listed.append("" if source.name == "index.html" else source.name)
    (root / "site" / "sitemap.xml").write_text(sitemap(listed))
    (root / "site" / "robots.txt").write_text(ROBOTS)
    return [*written, "sitemap.xml", "robots.txt"]


# What search engines are told (15 Nov: Search Console counted a page "HTTPS not evaluated"; with no sitemap Google
# found pages on its own, the contact form's answers among them): every page meant to be found, at its https address,
# and where that list is. A page whose header says `robots: noindex` is left out (and says so in its head).
ADDRESS = "https://friday-scheduler.com/"
ROBOTS = f"User-agent: *\nAllow: /\n\nSitemap: {ADDRESS}sitemap.xml\n"


def sitemap(names: list[str]) -> str:
    urls = "".join(f"  <url><loc>{ADDRESS}{name}</loc></url>\n" for name in sorted(names, key=lambda n: (n != "", n)))
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n'


if __name__ == "__main__":
    for name in build():
        print("wrote", name)
