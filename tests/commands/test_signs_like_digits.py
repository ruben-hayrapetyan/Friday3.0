"""Titles, rules, categories and searches with signs that look like digits and aren't numbers ("❶ first", "x² notes"):
everything a person can type them into takes them or says why not (23 Dec; why: tests/core/test_textnorm.py)."""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from tests.commands.helpers import App, new_app
from tests.core.test_textnorm import LOOKS_LIKE_A_DIGIT


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


@pytest.mark.parametrize("sign", LOOKS_LIKE_A_DIGIT)
def test_a_title_with_one_goes_everywhere_a_title_goes(app: App, sign: str) -> None:
    title = f"{sign} first"
    made = app.do("add", title=title, duration_min=45, due="2026-10-21T17:00", area=f"{sign}")["item"]
    assert made["title"] == title
    app.do("add", text=f"{title} ~1h")
    app.do("edit", id=made["id"], title=f"Room {sign} {title}")
    app.do("series_add", title=title, every="day", duration_min=30)
    app.do("add", title=title, when="fixed", start="2026-10-20T09:00", end="2026-10-20T10:00")
    app.do("done", id=made["id"], actual_min=30)
    app.do("duplicates")
    app.do("inbox")


@pytest.mark.parametrize("sign", LOOKS_LIKE_A_DIGIT)
def test_a_rule_or_a_block_with_one_is_read_or_refused(app: App, sign: str) -> None:
    for text in (f"no work after {sign}pm", f"at most {sign} hours a day", f"sleep at least {sign} hours",
                 f"{sign} minutes before gym", f"no {sign} after 9pm"):  # fmt: skip
        try:
            app.do("rule_add", text=text)
        except FieldError as refused:
            assert str(refused)
    with pytest.raises(FieldError):
        app.do("settle", block_key=f"T{sign}@Tue14:00", status="done")
