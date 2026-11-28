"""Random projects under each pace (28 Nov, the user: "make sure ... the different functionalities (front load, even,
backload) actually do something. and also make sure that there are no holes in the tests for these items"). The same
world planned three times, once per pace, each on its own calendar: every step whole, nothing after the due, every
wait kept (the chain, "doesn't wait", and steps waiting on several: core/steps.py), on track; and the paces order the
work: front-loaded earliest on average, toward the end latest, evenly between them."""

import tempfile
from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from friday.core.time import parse_local, to_utc
from friday.planner.service import replan
from tests.commands.helpers import TZ, App, new_app
from tests.commands.test_project_pace import PACES, middle, planned

DUE_DAYS = ["2026-10-24", "2026-10-26", "2026-10-28", "2026-10-30", "2026-11-01"]  # from Monday 19 Oct, 9am


def world(app: App, lengths: list[int], due: str, how: list[str], picks: list[list[int]], pace: str) -> list[int]:
    made = app.do("add", title="Lab report", preset="Project", due=f"{due}T17:00", firmness="hard")["item"]["id"]
    ids = [app.do("add", title=f"Part {n}", preset="Assignment", duration_min=m, parent_id=made)["item"]["id"]
           for n, m in enumerate(lengths)]  # fmt: skip
    for n, step in enumerate(ids):
        if how[n] == "alone":
            app.do("step_any_time", id=step, any_time=True)
        elif how[n] == "pick" and n:
            app.do("step_waits", id=step, after=[ids[k] for k in picks[n] if k < n])
    app.do("project_set", id=made, pacing=pace)
    replan(app.conn, app.now_utc)
    return ids


@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(data=st.data(), count=st.integers(2, 4), due=st.sampled_from(DUE_DAYS))
def test_random_projects_each_pace_keeps_everything_and_they_order_the_work(
    data: st.DataObject, count: int, due: str
) -> None:
    lengths = data.draw(st.lists(st.sampled_from([60, 120, 180, 240]), min_size=count, max_size=count))
    how = data.draw(st.lists(st.sampled_from(["chain", "alone", "pick"]), min_size=count, max_size=count))
    picks = [data.draw(st.lists(st.integers(0, max(0, n - 1)), unique=True)) for n in range(count)]
    end = to_utc(parse_local(f"{due}T17:00"), TZ)
    means = {}
    for pace in PACES:
        app = new_app(Path(tempfile.mkdtemp()), horizon_days=14)
        ids = world(app, lengths, due, how, picks, pace)
        found = planned(app)
        for step, minutes in zip(ids, lengths, strict=True):
            mine = sorted((s, e) for item, s, e in found if item == step)
            assert sum(e - s for s, e in mine) == minutes, (pace, step, mine)
            assert mine[-1][1] <= end, (pace, "after its due")
        [p] = app.do("projects")
        assert p["status"] == "on_track", (pace, p["status"])
        for step, before in p["waits"].items():
            first = min(s for item, s, _ in found if item == int(step))
            for b in before:
                assert first >= max(e for item, _, e in found if item == b), (pace, step, b)
        means[pace] = middle(app, ids)
    assert means["front"] < means["back"], means
    # evenly sits between them; a project of a few hours fits in a morning, so within the day is between
    assert means["front"] <= means["linear"] + 1440 and means["linear"] <= means["back"] + 1440, means
