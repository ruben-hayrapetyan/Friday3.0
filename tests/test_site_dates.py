"""The public site's dates in US order, as the app writes them (the user, 13 Dec: "Yes, US order"): What's new and the
terms' version through build_pages.notes_.long_date, and the pages' own words; never "12 December 2026"."""

import re
from pathlib import Path

from build_pages import notes_

ROOT = Path(__file__).parents[1]
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
DAY_FIRST = re.compile(rf"\b\d{{1,2}} ({MONTHS})\b|\b\d{{1,2}} – \d{{1,2}} ({MONTHS})\b")


def test_a_release_day_reads_month_day_year() -> None:
    assert notes_.long_date("2026-11-06") == "November 6, 2026"
    assert notes_.long_date("2026-12-12") == "December 12, 2026"


def test_no_page_writes_a_date_day_first() -> None:
    pages = sorted((ROOT / "pages").glob("*.html")) + sorted((ROOT / "site").glob("*.html"))
    found = {p.relative_to(ROOT).as_posix(): DAY_FIRST.findall(p.read_text()) for p in pages}
    assert not {name: hits for name, hits in found.items() if hits}
