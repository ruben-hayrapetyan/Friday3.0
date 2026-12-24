"""Friday's own PDF reader: `python -I -m friday.ingest.pdf_reader FILE` prints its words, as they stand on the page.

A program of its own, run by `llm.pdf_text`: a PDF from an email can be made to hang or crash whatever reads it, and
that must never be Friday's server."""

import logging
import re
import sys

from pypdf import PageObject, PdfReader


def words(page: PageObject) -> str:
    """The page as it's laid out, so a table's rows stay rows; its words in the order they were written, where its
    layout can't be worked out (a font pypdf doesn't know the widths of)."""
    try:
        return page.extract_text(extraction_mode="layout")
    except Exception:  # whatever the page did to it, its plain words may still come out
        return page.extract_text()


def main(path: str) -> None:
    logging.disable()  # pypdf's notes on what's odd about a file
    text = "\n\n".join(words(page) for page in PdfReader(path).pages)
    sys.stdout.buffer.write(re.sub(r"\n\s*\n\s*\n", "\n\n", text).encode("utf-8", "replace"))


if __name__ == "__main__":
    main(sys.argv[1])
