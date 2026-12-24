"""A PDF's words, read on any computer (the user's answer 22, 24 Dec: "yes to downloading pypdf"). No Mac comes with
`pdftotext`, so an ordinary syllabus couldn't be handed to codex, agy or a local model, and its quotes weren't checked;
Friday now carries a reader of its own, used where that program isn't. The PDFs here are made up."""

import base64
import subprocess
import sys
from pathlib import Path

import pytest

from friday.ingest import extract, llm

FIXTURE = Path(__file__).parents[1] / "fixtures" / "syllabus-line.pdf"
Cell = tuple[int, int, str]  # how far across and up the page, and its words


def pdf(*pages: list[Cell]) -> bytes:
    """A PDF with these words at these places, a page for each list."""
    kids = " ".join(f"{4 + 2 * n} 0 R" for n in range(len(pages)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for n, cells in enumerate(pages):
        drawn = "\n".join(f"BT /F1 11 Tf {x} {y} Td ({words}) Tj ET" for x, y, words in cells)
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {5 + 2 * n} 0 R "
                       f"/Resources << /Font << /F1 3 0 R >> >> >>")  # fmt: skip
        objects.append(f"<< /Length {len(drawn)} >>\nstream\n{drawn}\nendstream")
    out, starts = "%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        starts.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    table = "".join(f"{at:010} 00000 n \n" for at in starts)
    size = len(objects) + 1
    out += f"xref\n0 {size}\n0000000000 65535 f \n{table}trailer\n<< /Size {size} /Root 1 0 R >>\n"
    return (out + f"startxref\n{out.index('xref')}\n%%EOF\n").encode()


@pytest.fixture
def bare(monkeypatch: pytest.MonkeyPatch) -> None:
    """A computer with no `pdftotext`, as a Mac comes."""
    monkeypatch.setattr(llm, "pdftotext_path", lambda: None)


def squeezed(line: str) -> str:
    return " ".join(line.split())


TABLE = [(72, 700, "Problem set 3"), (300, 700, "October 30"), (72, 680, "Essay 2"), (300, 680, "November 6")]


@pytest.mark.usefixtures("bare")
class TestWithNothingInstalled:
    def test_its_words_are_read(self) -> None:
        assert llm.pdf_text(FIXTURE.read_bytes()) == "CHEM 2090 Problem Set 3 due October 30"

    def test_a_tables_rows_stay_rows(self) -> None:
        """Written column by column, as many programs do: each due date still beside its own work."""
        by_column = sorted(TABLE, key=lambda cell: cell[0])
        lines = [squeezed(line) for line in (llm.pdf_text(pdf(by_column)) or "").splitlines() if line.strip()]
        assert lines == ["Problem set 3 October 30", "Essay 2 November 6"]

    def test_every_page_is_read_in_order(self) -> None:
        said = llm.pdf_text(pdf(*[[(72, 700, f"Week {n}")] for n in range(1, 13)])) or ""
        assert [squeezed(line) for line in said.splitlines() if line.strip()] == [f"Week {n}" for n in range(1, 13)]

    @pytest.mark.parametrize(
        "data",
        [b"", b"%PDF-1.4", b"not a pdf at all", pdf([]), FIXTURE.read_bytes()[:200]],
        ids=["empty", "only its first line", "something else", "a scan", "cut short"],
    )
    def test_one_with_no_words_to_read_is_none(self, data: bytes) -> None:
        assert llm.pdf_text(data) is None

    def test_one_that_takes_forever_is_given_up(self) -> None:
        def stuck(args: list[str], **how: object) -> subprocess.CompletedProcess:
            assert how["timeout"]
            raise subprocess.TimeoutExpired(args, 1)

        assert llm.pdf_text(FIXTURE.read_bytes(), run=stuck) is None

    def test_it_is_read_apart_from_the_server(self) -> None:
        """A PDF from an email can be made to hang or crash whatever reads it: never Friday itself."""
        seen: list[list[str]] = []

        def run(args: list[str], **how: object) -> subprocess.CompletedProcess:
            seen.append(args)
            return subprocess.CompletedProcess(args, -11, stdout=b"", stderr=b"")  # it crashed

        assert llm.pdf_text(FIXTURE.read_bytes(), run=run) is None
        assert seen[0][0] == sys.executable and "-I" in seen[0]

    def test_a_syllabus_reaches_codex_as_its_words(self, tmp_path: Path) -> None:
        handed: dict[str, str] = {}

        def run(args: list[str], **how: object) -> subprocess.CompletedProcess:
            handed["prompt"] = str(how["input"])
            Path(args[args.index("-o") + 1]).write_text("{}")
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

        source = {"media_type": "application/pdf", "data": base64.b64encode(pdf(TABLE)).decode()}
        content = [{"type": "document", "source": source}, {"type": "text", "text": "Find the due dates."}]
        llm.CodexClient(tmp_path / "codex", run=run).create(
            model="m", system="s", messages=[{"role": "user", "content": content}]
        )
        assert "Essay 2" in handed["prompt"] and "November 6" in handed["prompt"]

    def test_the_words_an_ai_quotes_are_looked_for_in_it(self) -> None:
        assert "October 30" in (extract.text_in(base64.b64encode(FIXTURE.read_bytes()).decode()) or "")


class TestWithPdftotext:
    def test_it_is_asked_first(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(llm, "pdftotext_path", lambda: Path("/bin/pdftotext"))
        asked: list[str] = []

        def run(args: list[str], **how: object) -> subprocess.CompletedProcess:
            asked.append(args[0])
            return subprocess.CompletedProcess(args, 0, stdout=b"Its words", stderr=b"")

        assert llm.pdf_text(FIXTURE.read_bytes(), run=run) == "Its words" and asked == ["/bin/pdftotext"]

    @pytest.mark.parametrize("trouble", ["gone", "failed", "slow"])
    def test_fridays_own_reads_it_when_that_one_cant(self, monkeypatch: pytest.MonkeyPatch, trouble: str) -> None:
        monkeypatch.setattr(llm, "pdftotext_path", lambda: Path("/bin/pdftotext"))

        def run(args: list[str], **how: object) -> subprocess.CompletedProcess:
            if args[0] != "/bin/pdftotext":
                return subprocess.run(args, **how)  # type: ignore[call-overload]
            if trouble == "gone":
                raise FileNotFoundError(args[0])
            if trouble == "slow":
                raise subprocess.TimeoutExpired(args, 1)
            return subprocess.CompletedProcess(args, 1, stdout=b"", stderr=b"broken")

        assert llm.pdf_text(FIXTURE.read_bytes(), run=run) == "CHEM 2090 Problem Set 3 due October 30"
