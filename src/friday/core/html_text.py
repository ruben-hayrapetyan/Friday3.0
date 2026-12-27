"""A web page as the text a reader sees (a syllabus saved from Canvas, say), for reading tasks out of it: no scripts,
styles or navigation; each paragraph, heading and list item on its own line; a table's cells side by side in a row
("Week 3 | Oct 30 | PS 3 due"), so a schedule of due dates reads as one. Standard library only."""

import re
from html.parser import HTMLParser

SKIP = {"script", "style", "noscript", "template", "svg", "title", "nav", "button", "select"}
IN_HEAD = {"title", "meta", "link", "base", "style", "script", "noscript", "template"}  # all else is the page itself
BLOCK = {
    "p", "div", "br", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section", "article", "header",
    "footer", "main", "ul", "ol", "dl", "dt", "dd", "blockquote", "pre", "hr", "caption", "thead", "tbody", "aside",
}  # fmt: skip
CELL = {"td", "th"}
STRUCK = {"s", "del", "strike", "span"}  # a span too: Canvas's editor strikes out with one's style


# A cell this long is the page's layout, not a table's cell: its paragraphs keep their own lines.
CELL_TEXT = 300


class Reader(HTMLParser):
    def __init__(self, struck_out: bool = True) -> None:
        super().__init__(convert_charrefs=True)
        self.struck_out = struck_out  # whether text struck out is read
        self.strikes: list[tuple[str, bool]] = []  # the open tags that may strike out, and whether each does
        self.parts: list[str] = []
        self.skipping = 0
        self.in_head = False
        self.cells_in_row = 0
        self.cell_from: int | None = None  # where the open cell's parts begin
        self.in_pre = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # A page may leave out </head>, and <body> too: its first tag that can't be in a head ends it, as in a browser
        # (the audit, 23 and 24 Dec: it had "no text in it")
        self.in_head = tag == "head" or (self.in_head and tag in IN_HEAD)
        if tag == "body":
            self.skipping = 0
        elif tag in SKIP:
            self.skipping += 1
        elif tag in CELL:
            self.close_cell()  # a page may leave out </td> too
            self.parts.append(" | " if self.cells_in_row else "")
            self.cells_in_row += 1
            self.cell_from = len(self.parts)
        elif tag in BLOCK:
            if tag == "tr":
                self.close_cell()
                self.cells_in_row = 0
            self.parts.append("\n")
            self.in_pre = self.in_pre or tag == "pre"
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in STRUCK and not self.struck_out:
            struck = tag != "span" or "line-through" in (dict(attrs).get("style") or "")
            self.strikes.append((tag, struck))
            self.skipping += struck

    def handle_endtag(self, tag: str) -> None:
        if tag == "head":
            self.in_head = False
        elif tag in SKIP:
            self.skipping = max(0, self.skipping - 1)
        elif tag in CELL:
            self.close_cell()
        elif tag in BLOCK:
            if tag in ("tr", "table"):
                self.close_cell()
            self.parts.append("\n")
            self.in_pre = self.in_pre and tag != "pre"
        elif self.strikes and self.strikes[-1][0] == tag:
            self.skipping = max(0, self.skipping - self.strikes.pop()[1])

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("br", "hr"):
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.in_head and data.strip() and not self.skipping:
            self.in_head = False  # words of its own, with no tag before them
        if not self.skipping and not self.in_head:
            # the page's own line breaks are only how it was written, except in a <pre> (the audit, 23 Dec: a row
            # written with each cell on its own line came apart, its due date away from its work)
            self.parts.append(data if self.in_pre else re.sub(r"\s+", " ", data))

    def close_cell(self) -> None:
        """The cell's paragraphs on the one line its row is."""
        if self.cell_from is None:
            return
        text = "".join(self.parts[self.cell_from :])
        if len(text.strip()) <= CELL_TEXT:
            self.parts[self.cell_from :] = [text.replace("\n", " ")]
        self.cell_from = None


def html_text(html: str, struck_out: bool = True) -> str:
    """The page's text; without what's struck out when `struck_out` is off."""
    reader = Reader(struck_out)
    reader.feed(html)
    reader.close()
    lines = (re.sub(r"[ \t\r\f\v ]+", " ", line).strip(" |") for line in "".join(reader.parts).split("\n"))
    kept = [line.strip() for line in lines if line.strip()]
    return "\n".join(kept)


def looks_like_html(name: str, media_type: str, content: str) -> bool:
    head = content.lstrip()[:200].lower()
    return (
        media_type == "text/html"
        or name.lower().endswith((".html", ".htm"))
        or head.startswith(("<!doctype html", "<html"))
    )
