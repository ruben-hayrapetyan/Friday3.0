"""24 Dec, the user's answer: "Every month on the 31st" for Friday's own to-dos and routines is on a shorter month's
last day (it was skipped there), and on the 31st again the month after, whatever became of that one. Events pass such
a month over, as Google does. A whole Friday, New York."""

import json
from pathlib import Path

import pytest

from friday.commands.claude import context
from friday.commands.registry import Ctx
from friday.commands.writer import Writer
from friday.core.time import parse_utc, to_local
from friday.planner.store import load_settings
from tests.commands.helpers import App, new_app

THE_31ST = "rrule:FREQ=MONTHLY;BYMONTHDAY=31"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now="2026-12-28T09:00")


def on(app: App, what: str = "occurrence_date") -> list[str]:
    """Rent's open times: the day each stands for, or when it's due."""
    app.do("materialize")
    open_ = [i for i in app.table("items") if i["title"] == "Rent" and i["status"] == "todo"]
    if what == "occurrence_date":
        return [day[5:] for day in sorted(i[what] for i in open_)]
    return [
        to_local(parse_utc(at), "America/New_York").strftime("%m-%d %H:%M") for at in sorted(i[what] for i in open_)
    ]


def rent(app: App, every: str = THE_31ST, **more: object) -> int:
    app.do("series_add", title="Rent", every=every, start_date="2026-12-31", duration_min=15, **more)
    return app.table("series")[-1]["id"]


def of(app: App, day: str) -> int:
    return next(i["id"] for i in app.table("items") if i["title"] == "Rent" and i["occurrence_date"] == day)


@pytest.mark.parametrize("every", [THE_31ST, "month"])
def test_a_to_do_on_the_31st_is_on_a_shorter_months_last_day(app: App, every: str) -> None:
    rent(app, every)
    assert on(app) == ["12-31", "01-31", "02-28", "03-31"]
    app.at("2027-03-15T09:00")
    assert set(on(app)) >= {"04-30", "05-31", "06-30"}


def test_it_is_for_that_day_and_no_other(app: App) -> None:
    rent(app)
    due = on(app, "due_utc")
    assert [d for d in due if d.startswith(("02", "03"))] == ["02-01 04:00", "03-01 04:00"]  # its day, to its end


def test_a_typed_one_too(app: App) -> None:
    app.at("2027-02-10T09:00").do("add", text="rent every month on the 31st")
    app.do("add", text="Water plants every month on the 30th ~15m")
    open_ = {(i["title"], i["occurrence_date"]) for i in app.table("items")}
    assert ("rent", "2027-02-28") in {(t.lower(), d) for t, d in open_}
    assert ("Water plants", "2027-02-28") in open_ and ("Water plants", "2027-03-30") in open_


def test_a_bill_due_the_30th_is_due_on_februarys_last_day(app: App) -> None:
    app.do("add", text="Rent every month due the 30th 5pm")
    assert on(app, "due_utc") == ["12-30 17:00", "01-30 17:00", "02-28 17:00", "03-30 17:00"]


def test_an_event_still_passes_february_over(app: App) -> None:
    app.do("add", title="Rent", when="fixed", start="2026-12-31T10:00", end="2026-12-31T11:00", every=THE_31ST)
    assert "02-28" not in on(app) and "03-31" in on(app)
    assert "Monthly on the 31st" in [r["pattern"] for r in app.do("series_list")]


def test_the_ai_is_told_februarys_as_its_next(app: App) -> None:
    rent(app)
    app.at("2027-02-10T09:00").do("materialize")
    ctx = Ctx(app.conn, Writer(app.conn, 1), app.now_utc, "you", 1, load_settings(app.conn, 1))
    repeating = json.loads(context(ctx).removeprefix("Context:\n"))["repeating"]
    assert [(r["next"][:10], r["every"]) for r in repeating] == [("2027-02-28", THE_31ST.removeprefix("rrule:"))]


# Whatever becomes of February's, March's is on the 31st.


@pytest.mark.parametrize("every", [THE_31ST, "month"])
def test_done_skipped_or_moved_it_goes_back_to_the_31st(app: App, every: str) -> None:
    rent(app, every)
    app.do("edit", id=of(app, "2027-02-28"), due="2027-03-03T17:00")
    app.at("2027-03-02T09:00")
    assert "03-31" in on(app) and "03-28" not in on(app)
    app.do("done", id=of(app, "2027-02-28"))
    assert "03-31" in on(app) and "04-30" in on(app) and not {"03-28", "04-28"} & set(on(app))
    app.do("skip", id=of(app, "2027-04-30"))
    app.at("2027-05-02T09:00")
    assert "05-31" in on(app) and "05-30" not in on(app)


@pytest.mark.parametrize("due", [None, 17 * 60])
@pytest.mark.parametrize("every", [THE_31ST, "month"])
@pytest.mark.parametrize("again", [False, True])
def test_changed_from_februarys_on_it_goes_back_to_the_31st(app: App, every: str, due: int | None, again: bool) -> None:
    """Its later part starts on 28 Feb: "every month" from there was the 28th's for good."""
    series = rent(app, every, **({"due_offset_min": due} if due else {}))
    app.do("series_edit", id=series, from_date="2027-02-28", title="Rent", duration_min=30,
           **({"every": every} if again else {}))  # fmt: skip
    app.at("2027-03-01T09:00")
    assert {"03-31", "04-30", "05-31"} <= set(on(app)) and not {"03-28", "04-28", "05-28"} & set(on(app))
    app.do("series_edit", id=app.table("series")[-1]["id"], from_date="2027-04-30", duration_min=45)  # and once more
    app.at("2027-05-01T09:00")
    assert {"05-31", "06-30", "07-31"} <= set(on(app)) and "05-30" not in on(app)
    for row in app.do("series_list"):  # how its day is kept is Friday's own business
        assert "X-DAY" not in row["rule"] and "SKIP" not in row["rule"]


def test_a_new_pattern_of_another_day_is_that_days(app: App) -> None:
    series = rent(app, "month")
    app.do("series_edit", id=series, from_date="2027-02-28", every="rrule:FREQ=MONTHLY;BYMONTHDAY=28")
    app.at("2027-03-01T09:00")
    assert {"03-28", "04-28"} <= set(on(app)) and "03-31" not in on(app)


def test_ending_after_so_many_times_counts_februarys(app: App) -> None:
    series = rent(app)
    app.do("series_end", id=series, times=3)
    assert set(on(app)) == {"12-31", "01-31", "02-28"}
    row = app.do("series_list")[0]
    assert (row["ends"], row["left"]) == ("2027-02-28", 3)
    app.do("series_edit", id=series, from_date="2027-02-28", duration_min=30)
    assert set(on(app)) == {"12-31", "01-31", "02-28"}


def test_it_is_said_where_repeats_are_listed(app: App) -> None:
    rent(app)
    assert [r["pattern"] for r in app.do("series_list")] == ["Monthly on the 31st, or a shorter month's last day"]
    assert app.do("series_list")[0]["rule"] == THE_31ST.removeprefix("rrule:")


def test_a_repeat_saved_before_is_kept_as_it_was_written(app: App) -> None:
    """Nothing in the saved rule changes: one from before this has its shorter months the next night."""
    series = rent(app)
    saved = next(s for s in app.table("series") if s["id"] == series)
    assert saved["rrule"] == "FREQ=MONTHLY;BYMONTHDAY=31" and json.loads(saved["template"])["title"] == "Rent"
