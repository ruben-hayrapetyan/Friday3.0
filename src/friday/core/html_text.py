"""A web page as the text a reader sees (a syllabus saved from Canvas, say), for reading tasks out of it: no scripts,
styles or navigation; each paragraph, heading and list item on its own line; a table's cells side by side in a row
("Week 3 | Oct 30 | PS 3 due"), so a schedule of due dates reads as one. Standard library only."""

import re
from html.parser import HTMLParser

SKIP = {"script", "style", "noscript", "template", "svg", "head", "nav", "button", "select"}
BLOCK = {
    "p", "div", "br", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section", "article", "header",
    "footer", "main", "ul", "ol", "dl", "dt", "dd", "blockquote", "pre", "hr", "caption", "thead", "tbody", "aside",
}  # fmt: skip
CELL = {"td", "th"}


# A cell this long is the page's layout, not a table's cell: its paragraphs keep their own lines.
CELL_TEXT = 300


class Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipping = 0
        self.cells_in_row = 0
        self.cell_from: int | None = None  # where the open cell's parts begin
        self.in_pre = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "body":
            self.skipping = 0  # a page may leave out </head> (the audit, 23 Dec: it had "no text in it")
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

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIP:
            self.skipping = max(0, self.skipping - 1)
        elif tag in CELL:
            self.close_cell()
        elif tag in BLOCK:
            if tag in ("tr", "table"):
                self.close_cell()
            self.parts.append("\n")
            self.in_pre = self.in_pre and tag != "pre"

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("br", "hr"):
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skipping:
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


def html_text(html: str) -> str:
    reader = Reader()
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
