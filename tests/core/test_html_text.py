"""Mail written in HTML read as the text it shows: a line break or a rule starts a new line."""

from friday.core.html_text import html_text


def test_a_self_closed_break_or_rule_starts_a_new_line() -> None:
    assert html_text("Lab report<br/>due Friday<hr/>Prof") == "Lab report\ndue Friday\nProf"
    assert html_text("one<img src='x'/>two") == "onetwo"  # anything else self-closed adds nothing


# The audit, 23 Dec: a page whose whole body sits in one <form> (ASP.NET's do), or that leaves out </head>, was refused
# as having "no text in it".
def test_a_page_inside_a_form_is_read_without_its_buttons_and_menus() -> None:
    page = (
        '<html><head><title>x</title></head><body><form id="aspnetForm"><h1>CS 2112</h1><p>PS 1 due Oct 3</p>'
        "<select><option>Fall</option></select><button>Go</button></form></body></html>"
    )
    assert html_text(page) == "CS 2112\nPS 1 due Oct 3"


def test_a_page_that_leaves_out_the_end_of_its_head_is_read_from_its_body() -> None:
    assert html_text("<html><head><title>CS 2112</title><body><p>PS 1 due Oct 3</p></body></html>") == "PS 1 due Oct 3"
    assert html_text("<html><head><style>p{}</style></head><body><p>PS 1</p></body></html>") == "PS 1"


# 24 Dec, the audit: leaving out <body> too, as a hand-written page may, it still had "no text in it"
def test_a_page_that_leaves_out_its_body_too_is_read_from_its_first_words() -> None:
    page = "<html><head><title>CS 2112</title><meta charset='utf-8'><link rel='x'><style>p{}</style>%s"
    for first in ("<h1>Syllabus</h1><p>PS 1 due Oct 3</p>", "<b>Syllabus</b><br>PS 1 due Oct 3",
                  "<center>Syllabus</center><br><a href='x'>PS 1 due Oct 3</a>",
                  "<form><div>Syllabus</div><div>PS 1 due Oct 3</div></form>"):  # fmt: skip
        assert html_text(page % first) == "Syllabus\nPS 1 due Oct 3", first
    assert html_text("<head><title>x</title><script>var due = 1</script><nav>Home</nav><p>PS 1</p>") == "PS 1"
    assert html_text("<html><head><title>CS 2112</title></head><p>PS 1</p></html>") == "PS 1"  # </head> there


# ... and a table written with each cell on its own line, as most pages are, lost its rows
def test_a_row_is_one_line_however_the_page_is_written() -> None:
    page = """<table>
      <tr>
        <td>Week 3</td>
        <td><p>Oct 30</p></td>
        <td>
          PS 3
          due
        </td>
      </tr>
      <tr>
        <td>Week 4</td>
        <td></td>
        <td><div>Quiz 2</div><div>in class</div></td>
      </tr>
    </table>"""
    assert html_text(page) == "Week 3 | Oct 30 | PS 3 due\nWeek 4 | | Quiz 2 in class"


def test_a_wrapped_paragraph_is_one_line_and_a_pre_keeps_its_own() -> None:
    assert html_text("<p>Problem set 3 is\n due on Friday</p>") == "Problem set 3 is due on Friday"
    assert html_text("<p>Problem <b>set</b>\n<i>3</i></p>") == "Problem set 3"
    assert html_text("<pre>PS 3  Oct 30\nPS 4  Nov 6</pre>") == "PS 3 Oct 30\nPS 4 Nov 6"
    assert html_text("<ul>\n <li>PS 3\n <li>PS 4\n</ul>") == "- PS 3\n- PS 4"


def test_a_page_laid_out_in_a_table_keeps_its_paragraphs_lines() -> None:
    words = " ".join(["Problem sets are due on Fridays."] * 12)
    cell = f"<h1>CS 2112</h1><p>{words}</p><ul><li>PS 1 due Oct 3<li>PS 2 due Oct 10</ul>"
    assert (
        html_text(f"<table><tr><td>{cell}</td></tr></table>")
        == f"CS 2112\n{words}\n- PS 1 due Oct 3\n- PS 2 due Oct 10"
    )


def test_a_table_that_leaves_out_its_cells_ends_is_read_in_rows() -> None:
    assert html_text("<table><tr><td>Week 3\n<td>Oct 30\n<tr><td>Week 4\n<td>Nov 6</table>") == (
        "Week 3 | Oct 30\nWeek 4 | Nov 6"
    )


def test_struck_out_text_is_read_unless_asked_not_to() -> None:
    """An assignment's struck-out line is no longer asked for, so its size leaves it out (24 Dec, change 7)."""
    page = (
        '<p>Do <s>1–12</s> <span>problems</span> <span style="text-decoration:line-through">3 <b>and</b></span> 4</p>'
    )
    assert html_text(page) == "Do 1–12 problems 3 and 4"
    assert html_text(page, struck_out=False) == "Do problems 4"
