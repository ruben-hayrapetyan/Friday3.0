"""A rule violated in this plan, but on no one day, doesn't also say it was kept every day (30 Nov, a tester's notes:
"if a rule is violated in this plan, how is it kept on 13/13 days? what does kept 13/13 even mean?" — "Get to things
with no deadline", "Give meals and routines their ideal length" and "Keep the plan steady" said "Violated in this plan"
beside "kept 13 of 13 days"). What no one day carries (work left unplanned, the plan moving) isn't a day's, so the
count of days goes; a rule bent on days still counts them, in plain words."""

from datetime import date

from friday.commands.rules import kept_said

TODAY = date(2026, 11, 30)


def test_violated_on_no_one_day_has_no_count_of_kept_days() -> None:
    assert kept_said(days=13, bent=[], elsewhere=True) == ""


def test_kept_throughout_says_on_how_many_days() -> None:
    assert kept_said(days=13, bent=[], elsewhere=False) == "kept on all 13 days"


def test_bent_on_some_days_says_how_many_it_was_kept_on() -> None:
    assert kept_said(days=13, bent=["2026-12-01", "2026-12-03"], elsewhere=False) == "kept on 11 of 13 days"
    assert kept_said(days=13, bent=["2026-12-01"], elsewhere=True) == "kept on 12 of 13 days"


def test_no_days_no_count() -> None:
    assert kept_said(days=0, bent=[], elsewhere=False) == ""


def test_through_the_rules_page_unplanned_undated_work(tmp_path) -> None:  # noqa: ANN001
    """Black box: more undated work than the week holds is left unplanned, which no one day carries."""
    from friday.planner.service import replan
    from tests.commands.helpers import new_app

    app = new_app(tmp_path)
    for n in range(12):
        app.do("add", text=f"side project part {n} ~10h")
    for n in range(6):  # dated work, so the plan's days carry costs of their own
        app.do("add", text=f"problem set {n} ~4h due wed 23:59")
    replan(app.conn, app.now_utc)
    rules = app.do("rules")
    elsewhere = [r for r in rules if r["effect"] == "Violated in this plan"]
    assert elsewhere and [(r["name"], r["kept"]) for r in elsewhere] == [(r["name"], "") for r in elsewhere]
    assert all(r["kept"].startswith("kept on ") for r in rules if r["kept"])
