"""A date read from words must be the day the words say (23 Dec, the audit: "Essay 2 due October 2" came in as
October 12, 95% sure, as only the quote was looked for in the text). Glass box on Friday's date words and on the
check; the reason goes with the suggestion, beside how sure it is."""

import base64
from datetime import date
from typing import Any

import pytest

from friday.core.dates import names_the_day
from friday.ingest import extract
from tests.ingest.fakes import FakeClient

OCT_2 = date(2026, 10, 2)  # a Friday


@pytest.mark.parametrize("words", [
    "October 2", "due Oct. 2", "Oct 2nd, 2026", "Friday, October 2", "Fri 10/2", "10/02/2026", "2 October 2026",
    "2nd of October", "2026-10-02", "due Fridays", "October 2 at 11:59pm", "Oct 2–4", "Oct 1-2", "Oct 2, 9 and 16",
    "HW 3 (assigned September 25), due October 2", "Fri", "Tue/Fri 10:10–11:00", "next Friday at 5pm",
])  # fmt: skip
def test_words_that_name_the_day(words: str) -> None:
    assert names_the_day(words, OCT_2) is True


@pytest.mark.parametrize("words", [
    "October 12", "Oct 2, 2025", "November 2", "Thursday, October 2", "10/12", "Monday", "October 12, 2pm", "MONDAY",
    "2026-10-12", "Oct 12 by 2:00 pm", "October 12 at 2", "Oct 12 2-4pm", "12 October",
])  # fmt: skip
def test_words_that_name_another(words: str) -> None:
    assert names_the_day(words, OCT_2) is False


@pytest.mark.parametrize("words", ["due in week 3", "tomorrow at noon", "tonight", "by the end of the month", "", "5pm",
                                   "Problems 3-5", "you may submit 2 pages", "ch. 10-12", "in 3 days"])  # fmt: skip
def test_words_that_name_no_day(words: str) -> None:
    assert names_the_day(words, OCT_2) is None


@pytest.mark.parametrize("words", [
    "Chapters 3/4 due Friday", "Section 10/12, Fri", "Problem 2/3, Friday", "1/2 page due Friday", "ch. 3/4, Oct 2",
    "Problems 1/2, 3/4 due Fri", "pp 9/10 for Friday", "Lab 3/4 on 10/2",
])  # fmt: skip
def test_a_chapter_or_a_page_written_with_a_slash_is_no_date(words: str) -> None:
    """24 Dec, the audit: the right Friday was doubted, "the words don't say Fri, Oct 2", for the 3/4 beside it."""
    assert names_the_day(words, OCT_2) is True


@pytest.mark.parametrize("words", ["Fri 10/9", "Chapter 5 due Fri 10/9", "Reading, 10/9 or Fri"])
def test_a_date_beside_a_right_weekday_still_counts(words: str) -> None:
    """Both Fridays: the date is the one that tells a wrong reading."""
    assert names_the_day(words, OCT_2) is False


def essay(due: str, quote: str, confidence: float = 0.95, field: str = "due") -> dict[str, Any]:
    item = {"title": "Essay 2", "preset": "Assignment", field: due, "confidence": confidence}
    return {"is_syllabus": True, "items": [item | {"quotes": [{"field": field, "words": quote}]}]}


def read(answer: dict[str, Any], content: str, media_type: str = "text/plain") -> extract.Proposed:
    (found,), _, _ = extract.extract(
        FakeClient(answer), "m", content, media_type, date(2026, 9, 1), "America/New_York", [], ["Assignment"]
    )
    return found


SYLLABUS = "Essay 1 due September 18. Essay 2 due October 2. Essay 3 due in week 9."


class TestText:
    def test_a_date_the_words_dont_say_is_doubtful_and_says_so(self) -> None:
        found = read(essay("2026-10-12T23:59", "October 2"), SYLLABUS)
        assert found.input["due"] == "2026-10-12T23:59" and found.confidence <= 0.5
        assert found.quotes["due"] == "October 2" and "Mon, Oct 12" in found.quotes["doubt"]

    def test_the_day_the_words_say_is_as_sure_as_it_was(self) -> None:
        found = read(essay("2026-10-02T23:59", "October 2"), SYLLABUS)
        assert found.confidence == 0.95 and "doubt" not in found.quotes

    def test_midnight_at_the_end_of_the_day_is_that_day(self) -> None:
        assert read(essay("2026-10-03T00:00", "October 2"), SYLLABUS).confidence == 0.95

    def test_words_with_no_day_in_them_stay_as_they_are(self) -> None:
        assert read(essay("2026-10-30T23:59", "due in week 9"), SYLLABUS).confidence == 0.95

    @pytest.mark.parametrize("field", ["start", "end", "release"])
    def test_every_date_of_a_suggestion_is_looked_at(self, field: str) -> None:
        assert read(essay("2026-10-12T10:00", "October 2", field=field), SYLLABUS).confidence <= 0.5


PDF = base64.b64encode(b"%PDF-1.4").decode()


class TestPdf:
    def test_one_whose_text_friday_can_read_is_checked_like_text(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(extract, "pdf_text", lambda data: "Essay 2   due\n   October 2")
        assert read(essay("2026-10-02T23:59", "due October 2"), PDF, "application/pdf").confidence == 0.95
        assert read(essay("2026-10-12T23:59", "October 2"), PDF, "application/pdf").confidence <= 0.5

    def test_words_not_found_in_its_text_keep_the_date_and_seventy_percent(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A table's words can come out of a PDF in another order than the AI saw them."""
        monkeypatch.setattr(extract, "pdf_text", lambda data: "October 2 | Essay 2 | due")
        found = read(essay("2026-10-02T23:59", "Essay 2 due October 2"), PDF, "application/pdf")
        assert found.input["due"] == "2026-10-02T23:59" and found.confidence == extract.UNCHECKED_CONFIDENCE

    def test_one_it_cant_read_stays_at_seventy_and_its_words_still_count(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(extract, "pdf_text", lambda data: None)
        right = read(essay("2026-10-02T23:59", "October 2"), PDF, "application/pdf")
        assert right.confidence == extract.UNCHECKED_CONFIDENCE
        wrong = read(essay("2026-10-12T23:59", "October 2"), PDF, "application/pdf")
        assert wrong.confidence <= 0.5 and "doubt" in wrong.quotes

    def test_its_text_failing_to_read_fails_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def stuck(data: bytes) -> str:
            raise TimeoutError("pdftotext")

        monkeypatch.setattr(extract, "pdf_text", stuck)
        found = read(essay("2026-10-02T23:59", "October 2"), PDF, "application/pdf")
        assert found.confidence == extract.UNCHECKED_CONFIDENCE
