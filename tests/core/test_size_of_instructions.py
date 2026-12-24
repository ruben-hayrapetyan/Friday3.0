"""What an assignment's instructions say of its size (estimate/instructions.py; change 7, 24 Dec: "On this computer
only: Friday counts problems, pages, words and chapters itself"): each text as courses write them in Canvas, with what
a careful person would count. Many of its numbers aren't the work's size (points, dates, "3 pages max", a rubric's
rows), and where it can't be sure it counts nothing: a wrong size is worse than none."""

import time

import pytest
from hypothesis import given
from hypothesis import strategies as st

from friday.estimate.instructions import work_in
from friday.estimate.size import counted, size_of

WRITE = "pages to write"

SAID: list[tuple[str, str, dict[str, float]]] = [
    # ---- math and science: problems by their numbers ----
    ("the drawing's own", "<p>Do problems 1–8 and 12 of section 4.2.</p><p>Before class, read pp. 188–201.</p>",
     {"problems": 9, "pages": 14}),
    ("calculus, odd ones", "<p>Complete problems 1-21 odd from Section 3.4 (p. 212). Show all work for full credit. "
     "20 points.</p>", {"problems": 11}),
    ("odd before them", "<p>Read Chapter 5. Then do the odd-numbered problems 1–21 at the end of the chapter.</p>",
     {"chapters": 1, "problems": 11}),
    ("odd in brackets", "<p>Exercises 3.1–3.9 (odd only) and 3.14</p>", {"problems": 6}),
    ("two sections", "<p>Exercises 2, 4, 6, 8 from §2.3 and exercises 1–5 from §2.4. Due Friday, Oct 23 at 5 p.m.</p>",
     {"problems": 9}),
    ("the same numbers in two sections", "<ul><li>Section 5.1: problems 1-5</li><li>Section 5.2: problems "
     "1-5</li></ul>",
     {"problems": 10}),
    ("an extra one", "<p>Problems 4.12, 4.15, 4.20 and 4.31 in Kleppner.</p><p>Problem 4.31 is extra credit.</p>",
     {"problems": 3}),
    ("extra in the same line", "<p>Do problems 1–8; problem 9 is extra credit.</p>", {"problems": 8}),
    ("for extra credit", "<p>Do problems 1–8. For extra credit, do problems 9 and 10.</p>", {"problems": 8}),
    ("optional ones", "<p>Problems 1–8 (required), problems 9–12 (optional).</p>", {"problems": 8}),
    ("optional in brackets after", "<p>Turn in problems 2, 5 and 7. Suggested problems (not graded): 3, 9, 14–20.</p>",
     {"problems": 3}),
    ("a count with one extra", "<p>This problem set has 6 problems. Problem 4 is extra credit. Each problem is worth "
     "10 points.</p>", {"problems": 5}),
    ("left out", "<p>Problems 1–10, omit 4 and 7.</p>", {"problems": 8}),
    ("except", "<p>Do problems 11-20 except 13 and 17.</p>", {"problems": 8}),
    ("not to hand in", "<p>Do not turn in problems 5–8; they are for practice only. Turn in problems 1–4.</p>",
     {"problems": 4}),
    ("said twice", "<p>Do problems 1–8. Submit problems 1–8 as one PDF on Gradescope.</p>", {"problems": 8}),
    ("hints", "<p>Do problems 1–8. For problems 5–8, show every step. Hint for problem 3: use symmetry.</p>",
     {"problems": 8}),
    ("only one graded", "<p>Problems 3, 7, 12. Only problem 7 will be graded.</p>", {"problems": 3}),
    ("book numbers", "<p>Textbook problems: 4.1, 4.3, 4.7, 4.9–4.12</p>", {"problems": 7}),
    ("a chapter and a number", "<p>Problems 3-12, 3-15 and 3-20 from Hibbeler. Box your answers.</p>", {"problems": 3}),
    ("big numbers, no spaces", "<p>Problems 101,103,105 and problems 110,112,114 (p. 45)</p>", {"problems": 6}),
    ("letters", "<p>Do questions 2a, 2b and 5 on the handout.</p>", {"problems": 3}),
    ("numbers with a sign", "<p>Sec. 7.4 #1–9 odd, 15, 22</p>", {"problems": 7}),
    ("Q's", "<p>Answer Q1–Q6 in the notebook and submit the .ipynb.</p>", {"problems": 6}),
    ("points after the list", "<p>Problems 1–8, 20 points. Due 10/12.</p>", {"problems": 8}),
    ("each its own heading", "<h3>Problem 1 (10 points)</h3><p>Show that f is continuous.</p><h3>Problem 2 (15 points)"
     "</h3><p>Prove it.</p><h3>Problem 3 (15 points)</h3><p>Compute the integral.</p>", {"problems": 3}),
    ("headings, the last one extra", "<p><b>Problem 1.</b> Compute.</p><p><b>Problem 2.</b> Prove.</p><p><b>Problem 3 "
     "(extra credit).</b> Generalize.</p>", {"problems": 2}),
    ("points for each", "<p>Questions 1–5 are worth 2 points each; questions 6–10 are worth 4 points each.</p>",
     {"problems": 10}),
    ("crossed out", "<p><del>Problems 1–12</del> Problems 1–8</p>", {"problems": 8}),
    ("crossed out the way Canvas does", '<p><span style="text-decoration: line-through;">Do problems 1–12.</span> Do '
     "problems 1–6.</p>", {"problems": 6}),
    ("hard spaces and entities", "<p>Problems&nbsp;1&nbsp;&ndash;&nbsp;8, 12 &amp;&nbsp;15</p>", {"problems": 10}),
    ("one problem", "<p>Do Problem 6 and staple your pages.</p>", {"problems": 1}),
    ("one question", "<p>Answer question 3 on page 88 in 2-3 sentences.</p>", {"problems": 1}),
    # ---- counted for you ----
    ("all of them", "<p>Answer all 12 questions at the end of Chapter 3. Chapter 3 covers supply and demand.</p>",
     {"problems": 12}),
    ("a choice", "<p>Choose 2 of the following 5 questions and answer each in complete sentences.</p>",
     {"problems": 2}),
    ("in parts", "<p>Part A: 5 problems. Part B: 3 problems. 40 points in all.</p>", {"problems": 8}),
    ("the whole and its parts", "<p>There are 10 questions: 6 short questions and 4 long questions.</p>",
     {"problems": 10}),
    ("in words", "<p>Answer the five questions below in complete sentences (2–3 sentences each).</p>", {"problems": 5}),
    ("after its number", "<p>Homework 5: 8 problems from the packet. Work in groups of 3 if you like.</p>",
     {"problems": 8}),
    ("word problems", "<p>Solve the 10 word problems on the worksheet.</p>", {"problems": 10}),
    ("your choice", "<p>Do 10 problems of your choice from Chapter 6.</p>", {"problems": 10}),
    ("slides, then questions", "<p>Review slides 1–45 from Lecture 8, then complete the 10 practice questions.</p>",
     {"slides": 45, "problems": 10}),
    ("a video, then questions", "<p>Watch the video (12 minutes) and answer questions 1–6 on the worksheet.</p>",
     {"problems": 6}),
    ("proofs", "<p>Prove Theorems 2 and 3 from lecture. That's 2 proofs; write clearly.</p>", {"proofs": 2}),
    # ---- reading ----
    ("a chapter and its pages", "<p>Read Chapter 7 (pp. 201–238) before lab. Complete the pre-lab questions on page "
     "239.</p>", {"pages": 38}),
    ("a chapter of a book, and its pages", "<p>Read the introduction and Chapter 1 of <i>Discipline and Punish</i>, "
     "pp. 3–31. Come with two questions for discussion.</p>", {"pages": 29}),
    ("chapters and other pages", "<p>Read Chapters 1–3 and pages 40–50 of the reader.</p>",
     {"chapters": 3, "pages": 11}),
    ("two authors", "<p>Read: Smith, “The City,” pp. 1–20; Jones, “Streets,” pp. 5–15.</p>", {"pages": 31}),
    ("some skipped", "<p>Read pages 40-72 in the textbook (skip pages 50–55).</p>", {"pages": 27}),
    ("a shortened end", "<p>Read pp. 188-92 of the course packet.</p>", {"pages": 5}),
    ("here and there", "<p>Read pages 12, 15 and 18–22.</p>", {"pages": 7}),
    ("a seminar", "<p>Read Plato, <i>Republic</i>, Book VII (pp. 193–208), and post by Wednesday, October 21. 10 "
     "points.</p>", {"pages": 16}),
    ("a casebook", "<p>Casebook pp. 312–340. Be ready to brief <i>Erie</i>.</p>", {"pages": 29}),
    ("your own book", "<p>Read 30 pages of the novel you chose and mark 3 passages.</p>", {"pages": 30}),
    ("a heading and a chapter", "<h4>Reading: Chapter 4</h4><p>Quiz on Monday.</p>", {"chapters": 1}),
    ("one of them optional", "<p>Optional: read chapter 9.</p><p>Required: read chapter 8.</p>", {"chapters": 1}),
    ("pages by day", "<table><tr><th>Day</th><th>Reading</th><th>Homework</th></tr><tr><td>Mon</td><td>Read pp. 1–20"
     "</td><td></td></tr><tr><td>Wed</td><td>Read pp. 21–45</td><td>Problems 1–4</td></tr></table>",
     {"pages": 45, "problems": 4}),
    # ---- writing ----
    ("an essay", "<p>Write a 5–7 page essay, double-spaced, 12-point Times New Roman, 1-inch margins, MLA format. Cite "
     "at least 3 sources. Due 12/4 by 11:59 pm.</p>", {WRITE: 6}),
    ("words and pages of one paper", "<p>Your paper should be 1,500 words (about 5 pages), not counting the "
     "bibliography.</p>", {"words": 1500}),
    ("a discussion post", "<p>Post a 250-word response to the prompt, then reply to at least two classmates (100 words "
     "each).</p>", {"words": 250}),
    ("one question of several", "<p>In 500-750 words, respond to one of the following questions:</p><ol><li>Who is "
     "Ophelia?</li><li>What does the ghost want?</li></ol>", {"words": 625}),
    ("questions a paper answers", "<p>Answer the following 3 questions about the reading. Your response should be 600 "
     "words.</p>", {"words": 600}),
    ("at least", "<p>Write at least 500 words on a building you know.</p>", {"words": 500}),
    ("about", "<p>Aim for 1,000–1,200 words.</p>", {"words": 1100}),
    ("a word count", "<p>Reflection paper</p><p>Word count: 800–1000</p>", {"words": 900}),
    ("a lab report", "<p>Submit a lab report (4-6 pages including figures). See p. 3 of the manual for the format.</p>",
     {WRITE: 5}),
    ("a memo", "<p>Memo to the CFO: one page, single-spaced.</p>", {WRITE: 1}),
    ("a project", "<p>In groups of 3–4 students, write a final report of 10 pages. 15-minute presentation in week "
     "12.</p>", {WRITE: 10}),
    ("reading and writing", "<p>Read chapters 3 and 4 of Foner and write a one-page response.</p>",
     {"chapters": 2, WRITE: 1}),
    ("an article and its summary", "<p>Read the 14-page article by Autor, then write a 300-word summary.</p>",
     {"pages": 14, "words": 300}),
    ("a paper with its rubric", "<p>Write a 4–5 page paper on one poem.</p><table><tr><td>Thesis</td><td>20 "
     "pts</td></tr><tr><td>Length</td><td>4–5 pages; 3 pages or fewer loses 10 pts</td><td>10 "
     "pts</td></tr><tr><td>Sources</td><td>At least 2 sources</td><td>10 pts</td></tr></table>", {WRITE: 4.5}),
    # ---- numbers that aren't its size ----
    ("the most there may be", "<p>Length: 3 pages max.</p>", {}),
    ("no more than", "<p>Revise your essay. It may be no more than 2 pages, single-spaced.</p>", {}),
    ("not over", "<p>Do not exceed 1,200 words.</p>", {}),
    ("or less", "<p>Describe your topic in 200 words or less.</p>", {}),
    ("a word limit", "<p>Personal statement. Word limit: 500 words.</p>", {}),
    ("limited", "<p>Lab reports are limited to 5 pages.</p>", {}),
    ("where to look", "<p>See page 12 of the syllabus for the late policy.</p>", {}),
    ("where they are", "<p>On pages 45–47, do the odd exercises.</p>", {}),
    ("points only", "<p>Please complete the attached worksheet and submit a single PDF. Worth 20 points.</p>", {}),
    ("one extra, no more said", "<p>Problem 4 is extra credit.</p>", {}),
    ("what a chapter is about", "<p>Chapter 5 covers recursion. Come with questions.</p>", {}),
    ("what a test is on", "<p>The midterm covers Chapters 1–5. Bring a calculator.</p>", {}),
    ("a quiz", "<p>Quiz on chapters 4-6. 20 multiple choice questions, 30 minutes, one attempt.</p>", {}),
    ("a quiz in sentences", "<p>There are 25 questions. You have 60 minutes and 2 attempts.</p>", {}),
    ("a rubric alone", "<table><tr><td>Argument</td><td>4–5 pages of clear prose</td><td>10 "
     "pts</td></tr><tr><td>Sources</td><td>At least 2 sources</td><td>5 pts</td></tr></table>", {}),
    ("code", "<p>Implement the functions in a3.py. See Section 3 of the handout. This assignment is worth 40 points "
     "and is due Oct 12 at 11:59pm.</p>", {}),
    ("the set's own number", "<p>HW 7 problems are posted on the course website. Late work loses 10% a day.</p>", {}),
    ("a deadline", "<p>Problem set 9 is due at 5 p.m. on Friday.</p>", {}),
    ("office hours", "<p>Office hours for questions: 3-5 pm Tuesday in Phillips 219.</p>", {}),
    ("slides to make", "<p>Create a 10-slide presentation on your topic.</p>", {}),
    ("slides to hand in", "<p>Submit 3–5 slides that sum up your project.</p>", {}),
    ("words to learn", "<p>Study the 30 vocabulary words for Chapter 2.</p>", {}),
    ("a workbook", "<p>Workbook pages 45–48, due Monday.</p>", {}),
    ("photos of pages", "<p>Upload photos of pages 3–7 of your lab notebook.</p>", {}),
    ("questions to bring", "<p>Bring 2 questions about the lecture to section.</p>", {}),
    ("a page of rules", "<p>Page 12 of the lab manual has the safety rules.</p>", {}),
    ("a link's address", '<p><a href="https://canvas.school.edu/courses/1/pages/problems-1-40">Instructions</a> '
     "https://canvas.school.edu/courses/1/files/read-pages-10-60</p>", {}),
    ("numbers with no name", "<p>Section 5.1: 2, 4, 6, 9<br>Section 5.2: 1–15 odd</p>", {}),
    ("nothing", "", {}),
]  # fmt: skip


@pytest.mark.parametrize(("html", "holds"), [s[1:] for s in SAID], ids=[s[0] for s in SAID])
def test_instructions_count_as_a_careful_person_would(html: str, holds: dict[str, float]) -> None:
    assert work_in(html) == holds


# As plain text: written apart from the rules, to try them on what they hadn't seen
ALSO: list[tuple[str, dict[str, float]]] = [
    ("Please read Chapters 2 and 3 in the textbook and be prepared to discuss them in class.", {"chapters": 2}),
    ("Read Chapter 1: What is Economics?", {"chapters": 1}),
    ("Complete Problem Set 3 (attached). Submit your answers as a PDF. You may work with up to 3 students.", {}),
    ("Complete exercises 1-10 on pages 34-36.", {"problems": 10}),
    ("Problem Set 4: Ch. 5 #2, 6, 10, 14, 22", {"problems": 5}),
    ("Do the following problems from Stewart: 7.1: 3, 9, 15; 7.2: 1, 7, 21", {}),
    ("Chapter 3 homework problems: 3, 7, 12, 18, 25, 31", {"problems": 6}),
    ("Submit solutions to problems 2.3, 2.7, 2.11, and 2.15 in Griffiths.", {"problems": 4}),
    ("Solve problems 5 through 12 from the end of Chapter 9.", {"problems": 8}),
    ("You will find 6 problems in the attached PDF. Choose any 4 problems.", {"problems": 4}),
    ("Your essay must be between 1000 and 1500 words.", {"words": 1250}),
    ("Essay should be 4 to 6 pages long, 12-pt font, Times New Roman.", {WRITE: 5}),
    ("Final paper (10-12 pages) due December 15.", {WRITE: 11}),
    ("Write a two-page, double-spaced reflection on the documentary.", {WRITE: 2}),
    ("In a paragraph of 150-200 words, explain your thesis.", {"words": 175}),
    ("Submit a 1-page proposal describing your project. The final paper will be 8-10 pages.", {WRITE: 1}),
    ("Initial post: minimum of 300 words. Replies: minimum of 100 words each.", {"words": 300}),
    ("Read the assigned article and post a 200 word summary. Respond to 2 classmates.", {"words": 200}),
    ("Take the reading quiz. It has 10 questions and you get 2 attempts.", {}),
    ("This exam covers chapters 6-9 and has 40 questions.", {}),
    ("Watch Lecture 12 and take notes. The slides are 45 pages.", {}),
    ("Read pages 101-124 of The Things They Carried.", {"pages": 24}),
    ("Finish Part 1 of the novel (pages 1–95).", {"pages": 95}),
    ("Read Act 1 of Hamlet (pp. 5-41)", {"pages": 37}),
    ("Read Kant pp. 7–33 (Ak. 4:393–4:405) for Tuesday.", {"pages": 27}),
    ('Reading: Marx, "Estranged Labour" (12 pages)', {"pages": 12}),
    ("Read the case (HBS 9-706-447), 18 pages, and prepare answers to the 4 discussion questions.",
     {"pages": 18, "problems": 4}),
    ("Lab 5: Complete the pre-lab (5 questions) before you come to lab.", {"problems": 5}),
    ("Answer questions 1, 2, and 4 from the Lab manual, page 57.", {"problems": 3}),
    ("Complete the worksheet: problems 1-15 (skip #9).", {"problems": 14}),
    ("Do all the odd problems 1-31 except 17.", {"problems": 15}),
    ("Section 2.1: 1-15 odd problems", {"problems": 8}),
    ("Exercises 1.1.4, 1.1.7, 1.1.9", {}),
    ("Implement 3 functions and answer 2 written questions in answers.txt.", {"problems": 2}),
    ("Write 3 test cases per function. 30 points total: 5 points per test.", {}),
    ("Q1 (20 pts) ...\nQ2 (30 pts) ...\nQ3 (50 pts) ...", {"problems": 3}),
    ("Problems 1-4 are due Monday; problems 5-8 are due Wednesday.", {"problems": 8}),
    ("Complete at least 5 of the 10 problems.", {"problems": 5}),
    ("Pick one of the 3 essay questions and write a 3-page essay.", {WRITE: 3}),
    ("Read 'Bartleby' and answer the 5 questions in 1-2 sentences each.", {"problems": 5}),
    ("Record a 3-minute video introducing yourself.", {}),
    ("Annotate pages 10-20 of the PDF.", {"pages": 11}),
    ("Presentation: 8-10 slides, 10 minutes.", {}),
    ("Review the slides from week 4 (35 slides).", {"slides": 35}),
    ("Complete your lab report. The report should not be longer than 6 pages.", {}),
    ("Text: 500 words. Images: at least 3.", {"words": 500}),
    ("Translate sentences 1-10 on p. 45.", {}),
    ("Listen to Chapter 3 of the podcast.", {}),
    ("Homework: page 112, problems 4-9.", {"problems": 6}),
    ("Homework: p. 112 #4-9, 12", {"problems": 7}),
    ("Revise your 5-page draft using the peer comments.", {}),
    ("Peer review two papers (5 pages each).", {}),
    ("Use the word bank: 10 words.", {}),
    ("Your answer to each question should be about 100 words. There are 4 questions.", {"problems": 4}),
    ("Answer the following in 300 words: What is justice? Refer to at least 2 readings.", {"words": 300}),
    ("Memorize the 20 vocabulary words on page 63.", {}),
    ("In chapter 4, the author claims that ... Do you agree? 1 page.", {}),
    ("Read Section 3.2 and do Exercises 3.2.1-3.2.5.", {}),
    ("Problems 14-1 to 14-5", {}),
    ("Submit problems 1, 2, 3 of HW6 by Friday 10/23 at 11:59pm.", {"problems": 3}),
    ("Complete the module by 10/12. It has 3 pages and 2 quizzes.", {}),
    ("Read Ch. 3-4, and pp. 88-95 in the course reader.", {"chapters": 2, "pages": 8}),
    ("Prof. Lee's office is on page 2 of the syllabus. Read chapters 7, 8.", {"chapters": 2}),
    ("Questions? Email me at jd123@cornell.edu or call 607-255-1000.", {}),
    ("Do 20 math problems a day.", {}),
    ("Each student will do 3 problems.", {"problems": 3}),
    ("Lose 5 points for each page over 10 pages.", {}),
    ("Prepare a poster (36x48 in). Include 300 words of text at most.", {}),
    ("Overview\nIn this assignment you will practice loops.\nTasks\n1. Read Chapter 6 of Think Python.\n2. "
     "Complete Exercises 6.1 - 6.5.\n3. Upload ex6.py.\nGrading: 10 points", {"chapters": 1, "problems": 5}),
    ("This week's readings: Weber pp. 1-34; Durkheim pp. 50-77", {"pages": 62}),
    ("Required reading: pp. 14–29. Recommended reading: pp. 30–60.", {"pages": 16}),
    ("READ pages 5-10 AND answer questions 1-4 on page 11", {"pages": 6, "problems": 4}),
    ("Do #1-20 on the handout", {"problems": 20}),
    ("Textbook p. 233 #12-20 even", {"problems": 5}),
    ("Chapter 8 Review Questions 1-10 (p. 210)", {"problems": 10}),
    ("Ch. 12 Problems: 12.4, 12.8, 12.15, 12.22, 12.31", {"problems": 5}),
    ("HW10 is on Webwork. 15 problems, unlimited attempts.", {}),
    ("WebAssign 4.3 (14 questions). Due Sunday.", {"problems": 14}),
    ("Complete the Achieve homework for Chapter 9 (25 questions, 3 attempts per question).", {}),
    ("Case write-up: maximum two pages, single spaced, plus exhibits.", {}),
    ("Policy memo (no more than 1,000 words).", {}),
    ("Write a 1,200-1,500-word comparative analysis of two of the poems we read.", {"words": 1350}),
    ("This is a 4-page paper worth 25% of your final grade.", {WRITE: 4}),
    ("You must cite 5 scholarly sources, 3 of which are books. Paper length: 8 pages (not including references).",
     {WRITE: 8}),
    ("Submit your outline (1 page) by Oct 20, rough draft (5 pages) by Nov 3, and final draft (8 pages) by Dec "
     "1.", {WRITE: 14}),
    ("Journal 3: Respond to the prompt in at least one full page.", {WRITE: 1}),
    ("Please read the syllabus (6 pages) and post one question.", {"pages": 6}),
    ("Read ch. 1-2 (pp. 1-45) by Wed. and ch. 3 (pp. 46-70) by Fri.", {"pages": 70}),
    ("Skim chapter 10; read chapter 11 carefully.", {"chapters": 2}),
    ("Study chapters 1-5 for the final exam.", {}),
    ("Review Chapters 1-3 before class.", {}),
    ("Problems from Chapters 3 and 4 will be on the test.", {}),
    ("Complete the even problems from 2-20 in section 1.3.", {"problems": 10}),
    ("Solve problems 1a-c, 2, and 3.", {}),
    ("Lab notebook pages 12-15 will be checked.", {}),
    ("We will grade 3 problems chosen at random. Do problems 1-9.", {"problems": 9}),
    ("You will be graded on 3 problems.", {}),
    ("Do any three of problems 1-5.", {"problems": 3}),
    ("Complete 3 out of 5 exercises.", {"problems": 3}),
    ("Pick ONE question and write 750 words.", {"words": 750}),
    ("Part I (30 points): Problems 1-3. Part II (70 points): Problems 4-10.", {"problems": 10}),
    ("Due 11/3: Read pp. 100–130.\nDue 11/5: Read pp. 131–160.", {"pages": 61}),
    ("Post by 5 pm. Reply to 2 posts, 50 words each.", {}),
    ("Your slides should have no more than 20 words per slide.", {}),
    ("Write a program that prints pages 1 through 10.", {}),
    ("Print pages 3-5 and bring them to lab.", {}),
    ("Fill out pages 2-4 of the packet.", {}),
    ("The book has 320 pages. Read it by November.", {}),
    ("Homework 6 (10 problems, 100 points)", {"problems": 10}),
    ("Answer the discussion questions at the end of the chapter (there are 6 questions).", {"problems": 6}),
    ("Write 5 sentences using the words on page 30.", {}),
    ("Read 3 poems and annotate them.", {}),
    ("Read Genesis 1-11.", {}),
    ("Finish Problem 3 from Tuesday's lab and start Problem 4.", {"problems": 2}),
    ("Proof portfolio: submit 3 proofs, each on its own page.", {"proofs": 3}),
    ("Prove problems 3.4 and 3.9.", {"problems": 2}),
    ("Take a picture of problems 1-6 and upload it.", {"problems": 6}),
    ("Complete the Chapter 4 quiz (20 questions).", {}),
    ("Do the first 5 problems on the sheet.", {"problems": 5}),
    ("Read the first three chapters of Emma.", {"chapters": 3}),
    ("Assignment 4 - 10 problems", {"problems": 10}),
    ("Extra credit (up to 5 points): problems 11 and 12.", {}),
    ("Exercise 30 minutes a day and log it.", {}),
    ("Read through page 60.", {}),
    ("Read up to p. 60.", {}),
    ("Read to page 60.", {}),
    ("Complete problems 1-5 in groups of 4 students. Each group submits 1 pdf.", {"problems": 5}),
    ("For Thursday: Rousseau, Second Discourse, pp. 37-60 and 65-71.", {"pages": 31}),
    ("Solve the following: (a) x+1=2 (b) x^2=4. Total 10 points.", {}),
    ("Problems: 2.1, 2.5(a,b), 2.9", {"problems": 3}),
    ("Problems 5.2, 5.3, 5.7 and 5.12 (Boyd & Vandenberghe)", {"problems": 4}),
    ("Please complete the following 3 problems using MATLAB.", {"problems": 3}),
    ("Prelab: read pages 1-6 of the lab handout and answer the 4 prelab questions.", {"pages": 6, "problems": 4}),
    ("Submit a 2-3 page lab report with 3 figures and 1 table.", {WRITE: 2.5}),
    ("Write-up should be about 2 pages.", {WRITE: 2}),
    ("Your group will submit a 15-20 page business plan.", {WRITE: 17.5}),
    ("Give a 10-minute talk with 5 slides.", {}),
    ("Complete the CITI training (7 modules, about 3 hours).", {}),
    ("Compose 16 measures of music in 3/4 time.", {}),
    ("Read the Supreme Court opinion (majority only, pp. 1-28 of the slip opinion).", {"pages": 28}),
    ("Brief the following cases: Pennoyer (p. 57), International Shoe (p. 74).", {}),
    ("Exercises: Chapter 2: 1, 4, 5; Chapter 3: 2, 6", {}),
    ("From the book: Ch. 4, problems 1, 3, 5, 8", {"problems": 4}),
    ("From the textbook, exercises 14, 18, 22, and 26 on pg. 311.", {"problems": 4}),
    ("Problem 1 (20 pts), Problem 2 (30 pts), Problem 3 (50 pts)", {"problems": 3}),
    ("Do problems 4 and 5 on the back of page 3.", {"problems": 2}),
    ("Solutions to problems 1-5 are posted.", {}),
    ("Problems 1-5 of last week are due again if you scored below 70%.", {"problems": 5}),
    ("Read two of the four articles posted.", {}),
    ("Draft an email of 100-150 words to your landlord in Spanish.", {"words": 125}),
    ("Schreiben Sie 200 Wörter.", {}),
    ("Write a 5-paragraph essay.", {}),
    ("Write 5 paragraphs, about 800 words total.", {"words": 800}),
    ("Blog post 2: 400-600 words with at least 2 images.", {"words": 500}),
    ("Read the Iliad, Books 1-4.", {}),
    ("For this assignment you will read 4 short articles (2-3 pages each) and answer 1 question on each.", {}),
    ("Practice exam: 30 questions. Not graded.", {}),
    ("Do 5 problems per section for sections 1-3.", {}),
    ("Homework 3 consists of 7 questions. Questions 1-4 are multiple choice, 5-7 are free response.", {}),
    ("Your answers should fit on 1 page.", {}),
    ("Attach page 1 of your tax form.", {}),
    ("Type your answers. Problems 1-6.", {"problems": 6}),
    ("The assignment has two parts. Part 1 has 4 problems, Part 2 has 3 problems.", {"problems": 7}),
    ("Exercise 1\nWrite a function.\nExercise 2\nTest it.\nExercise 3\nTime it.", {"problems": 3}),
    ("Question 1 of 3: What is a cell?", {}),
    ("See the rubric: 5 pages earns full credit.", {}),
    ("Turn in: 1) outline 2) 3 pages of the script 3) budget", {}),
    ("Do problems 1-8 in Chapter 3 & problems 2-5 in Chapter 4", {"problems": 12}),
    ("Do all exercises in Chapter 2 (there are 24 exercises).", {"problems": 24}),
    ("Read 50 pages of any memoir. Write 1 page about it.", {"pages": 50, WRITE: 1}),
    ("Hand in problems 3, 4, and 8 only; the rest are for practice.", {"problems": 3}),
    ("Do problems 1-8 but turn in only problems 3 and 4.", {"problems": 8}),
    ("Chapter 11 problems 2, 7, 8, 14; Chapter 12 problems 1, 3", {"problems": 6}),
    ("Read for 30 minutes and log 5 new words.", {}),
    ("Finish chapter 5 worksheet, 12 problems.", {"problems": 12}),
    ("Section 1.1 problems 3-15 odd; section 1.2 problems 2-10 even.", {"problems": 12}),
    ("Section 3.1 Exercises 1 – 25 (odds)", {"problems": 13}),
    ("Read §§ 1-10 of the Phenomenology.", {}),
    ("Create a one-page infographic.", {}),
    ("Prepare a 1-page resume and a cover letter.", {WRITE: 1}),
    ("Your 3-page paper must include a 100-word abstract.", {WRITE: 3, "words": 100}),
    ("For this homework, do the following from Chapter 2 of Axler: 2A: 1, 5, 11; 2B: 3, 5, 7", {}),
    ("Prob. 3.12, 3.15, 3.18 (Sipser, 3rd edition)", {"problems": 3}),
    ("Written problems (pencil and paper): 1. Show that... 2. Prove that...", {}),
    ("Do problems 1 – 5 (all parts)", {"problems": 5}),
    ("Please answer Questions 1-3 on p. 88 and Questions 5-7 on p. 92.", {"problems": 6}),
    ('Read Ch. 5, "The Cell", up through p. 140', {"chapters": 1}),
    ("Read pages 12-14 and page 20.", {"pages": 4}),
    ("Skim pp. 1-50; read pp. 51-75 closely.", {"pages": 75}),
    ("In your own words (300-500), describe your experience.", {}),
    ("Your essay will be graded on: thesis (10 points), 3 examples (15 points), and 1000 word minimum (5 "
     "points).", {"words": 1000}),
    ("Every page over the limit of 5 pages costs 5 points.", {}),
    ("5 page limit, 11 pt font.", {}),
    ("Your reading for this week is Chapter 12.", {"chapters": 1}),
    ("The textbook reading (Ch. 8, pp. 220-251) should be done before the video.", {"pages": 32}),
    ("Complete the 3 thermodynamics problems posted under Files.", {"problems": 3}),
    ("A total of 12 problems: 4 from each section.", {"problems": 12}),
    ("Do four problems from Section A and two problems from Section B.", {"problems": 6}),
    ("Read one chapter of your choice.", {"chapters": 1}),
    ("Write a letter to the editor (about 1 page).", {WRITE: 1}),
    ("Complete 20 pushups.", {}),
    ("Mark up pages 1-3.", {"pages": 3}),
    ("Look over problems 1-10 from last week.", {}),
    ("Problem 7 is due Friday.", {}),
    ("Submit a draft of pages 1-10 of your thesis.", {}),
    ("Lecture slides 1-30 cover this material.", {}),
    ("See slides 5-10.", {}),
    ("Go through slides 12-40 and fill in the outline.", {"slides": 29}),
    ("Read the introduction (pp. xi-xxv) and chapter 1 (pp. 1-30).", {"pages": 30}),
    ("Write one paragraph (5-7 sentences).", {}),
    ("Midterm paper: 6-8 pp., double-spaced.", {}),
    ("Do the reading: Fanon, 35-94.", {}),
    ("pp. 35-94 in Fanon", {"pages": 60}),
    ("Homework 5\nDue: Friday, October 23\nReading: Sections 5.1-5.3\nProblems: 5.1.2, 5.1.4", {}),
    ("Problems 8.1–8.4, 8.7, 8.10–8.12", {"problems": 8}),
    ("Check your understanding: questions 1-5 (answers on p. 300)", {"problems": 5}),
    ("The first 3 questions are review; the last 7 questions are new.", {}),
    ("Complete problem 1 of the attached and one additional problem from the set.", {"problems": 1}),
    ("Choose one: (a) write a 5-page paper; (b) make a 10-minute video.", {WRITE: 5}),
    ("Read this 2,500 word essay and comment.", {}),
    ("Your word count must be between 700 and 900.", {"words": 800}),
    ("Reading Response #4: In 250-300 words, respond to the assigned reading (Foucault, pp. 135-169).",
     {"pages": 35, "words": 275}),
    ("Homework #7: 2.4 #1, 5, 7, 9; 2.5 #3, 11", {"problems": 6}),
    ("From Chapter 6: Exercises 6.1, 6.3 and Problems 6.2, 6.8.", {"problems": 4}),
    ('Complete problems 1-4 of the "Forces" packet, showing all work (5 pts each).', {"problems": 4}),
    ("Submit a PDF with your solutions to all 6 problems.", {"problems": 6}),
    ("Your code must pass all 12 tests. Problem 1: fizzbuzz. Problem 2: primes.", {"problems": 2}),
    ('Read "The Lottery" (8 pages). Answer the 10 comprehension questions in complete sentences.',
     {"pages": 8, "problems": 10}),
    ("Draft 1: at least 3 pages.", {WRITE: 3}),
    ("Conduct 2 interviews and write up a 2–3 page summary of each.", {}),
    ("The final exam has 5 problems and is worth 35%.", {}),
    ("Finish reading Chapters 9 through 12 of The Great Gatsby and write a one-page response.",
     {"chapters": 4, WRITE: 1}),
    ("Read pages 5-9, 14-20 in your packet", {"pages": 12}),
    ("Do exercises A1-A5", {}),
    ("Finish the Chapter 3 packet.", {}),
    ("Complete the reading guide for Chapters 3 and 4.", {}),
    ('Read and annotate "Letter from Birmingham Jail" (pp. 1–9), then answer questions 1–6 in complete '
     'sentences.', {"pages": 9, "problems": 6}),
    ("Workbook pp. 23-25", {}),
    ("Libro p. 45, act. 1-5; cuaderno p. 23", {}),
    ("Do Problems 1 through 6 in the pdf attached; problem 6 is a bonus problem.", {"problems": 5}),
    ("Note: Problem 5 has been removed. Do problems 1-4 and 6-8.", {"problems": 7}),
    ("There are 3 parts with 5 questions each.", {}),
    ("Complete all 15 of the practice problems on Khan Academy.", {"problems": 15}),
    ("Please submit one page, double spaced, answering the following: 1) What was the main claim? 2) ...", {WRITE: 1}),
    ("Submit your 10-page paper as a Word document. 12 point font, 1 inch margins.", {WRITE: 10}),
    ("Up to 3 students per group. Problems 1-3: 10 points each.", {"problems": 3}),
    ("You will complete 2 problem sets per week.", {}),
    ("The homework is graded out of 20 points, 4 points for each of 5 problems.", {"problems": 5}),
    ("Late homework loses 10% per day. Do problems 2-6.", {"problems": 5}),
    ("See Chapter 3 for help. Do problems 3.1-3.6.", {"problems": 6}),
    ("Section 4.1 (pages 210-218) Exercises #3-21 odd", {"problems": 10, "pages": 9}),
    ("HW: read 210-218, do #3-21 odd", {"problems": 10}),
    ("Do the odd-numbered problems 1-19", {"problems": 10}),
    ("Do problems 1, 3, 5, ..., 19", {}),
    ("Read the article and the 14-page appendix.", {"pages": 14}),
    ("Submit slides (10-15) for your talk.", {}),
    ("Write a story of no fewer than 500 words.", {"words": 500}),
    ("Minimum 750 words.", {"words": 750}),
    ("750 words minimum", {"words": 750}),
    ("approximately 1,000 words", {"words": 1000}),
    ("~600 words", {"words": 600}),
    ("Each answer 100-200 words.", {}),
    ("Problems 7-12 from Homework 3 will be discussed in class.", {}),
    ("Bring 2 questions to class. Post 3 questions about the reading.", {}),
    ("Answer three of the questions below in 1-2 paragraphs each.", {"problems": 3}),
    ("Read one of the following chapters: 3, 4, 5.", {"chapters": 1}),
    ("Read chapter 3 or 4.", {"chapters": 1}),
    ("You should have read Chapter 2 by now.", {"chapters": 1}),
    ("Complete exercise 3 (page 40)", {"problems": 1}),
    ("(1) Read Ch. 4. (2) Do problems 4.1-4.5. (3) Post 1 question.", {"chapters": 1, "problems": 5}),
]  # fmt: skip


@pytest.mark.parametrize(("text", "holds"), ALSO)
def test_other_courses_are_counted_as_carefully(text: str, holds: dict[str, float]) -> None:
    assert work_in(text.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>")) == holds


def test_its_title_says_whether_its_pages_are_written() -> None:
    """ "4 pages, due Monday" under "Essay 2" is an essay's four pages; under "Assignment 3" it could be anything."""
    assert work_in("<p>4 pages, due Monday.</p>", "Essay 2") == {WRITE: 4}
    assert work_in("<p>4 pages, due Monday.</p>", "Assignment 3") == {}


def test_its_title_says_its_chapters_are_a_reading() -> None:
    assert work_in("<p>Ch. 4–6</p>", "Week 3 reading") == {"chapters": 3}
    assert work_in("<p>Ch. 4–6</p>", "Midterm") == {}


@pytest.mark.parametrize("title", ["Chapter 1 reading", "Ch. 4 Reading", "BIO 101: Chapter 12 readings", "Read ch. 7",
                                   "Reading: Chapter 3", "Finish chapter 9 reading for Monday"])  # fmt: skip
def test_one_chapters_reading_is_a_chapter(title: str) -> None:
    """24 Dec, change 7: "Chapter 1 reading" was a chapter's hour, and for a moment, with instructions counted more
    carefully, held nothing (tests/system/test_learned_pipeline.py)."""
    assert counted(title) == {"chapters": 1}


@pytest.mark.parametrize("title", ["Chapter 4 quiz", "Chapter 4 reading guide", "Chapter 4 reading quiz", "Chapter 4"])
def test_a_chapters_other_work_isnt_reading_it(title: str) -> None:
    assert counted(title) == {}


@pytest.mark.parametrize(("text", "holds"), [
    ("Do problems 1–8 &amp; 12", {"problems": 9}),  # an entity, and no tag
    ("Answer if x <y and y> z.\n\nRead pp. 10–19\nTurn in 4 problems", {"problems": 4, "pages": 10}),
    ('<section title="problems 1-30">Do problems 1–3</section>', {"problems": 3}),
    ('Do problems 1–3<br><img alt="problems 1-30" src="x">', {"problems": 3}),
    ("a page of <script>problems 1-30</script> nothing", {}),
])  # fmt: skip
def test_plain_text_is_read_as_well_as_a_page(text: str, holds: dict[str, float]) -> None:
    """A calendar link's description is plain text from one school and a web page's part from another."""
    assert work_in(text) == holds


def test_some_chapters_reading_is_all_of_them() -> None:
    assert counted("Chapters 4-6 reading") == {"chapters": 3}


def test_long_instructions_are_read_in_a_moment() -> None:
    """A page pasted from a book's worth of text, or made to be slow, mustn't hold up the reading of Canvas."""
    for text in ("1 " * 200_000, "problems " + "1, " * 100_000, "<p>" * 50_000 + "read pp. " * 50_000, "((((" * 50_000,
                 "no more than " * 40_000 + "5 pages"):  # fmt: skip
        began = time.perf_counter()
        work_in(text)
        assert time.perf_counter() - began < 2, text[:20]


@given(st.text(max_size=300), st.text(max_size=20))
def test_anything_can_be_read(html: str, title: str) -> None:
    assert all(n > 0 for n in work_in(html, title).values())


def test_notes_of_your_own_are_read_as_carefully() -> None:
    """The same words in a to-do's notes: they're counted by the same rules."""
    assert size_of("PSET 4", "Do problems 1–8; problem 9 is extra credit. 20 points.").parts == (("problems", 8),)
    assert size_of("PSET 4", "Quiz on chapters 4-6 afterwards") is None
