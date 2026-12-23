"""Learning from tracked sleep: which night a tap belongs to, what a night says, and the times and routine learned."""

from datetime import date, datetime, timedelta

from friday.learn.sleep import Change, Mark, Night, changes, learn, nights_from, shortfall_hours

DAY_START = 4 * 60


def mark(kind: str, at: str, n: list[int] = [0]) -> Mark:  # noqa: B006  (a counter for ids)
    n[0] += 1
    return Mark(n[0], kind, datetime.fromisoformat(at))


def test_a_bedtime_after_midnight_is_the_night_before() -> None:
    nights = nights_from([mark("bed", "2026-10-20T01:10"), mark("up", "2026-10-20T08:40")], [], DAY_START)
    (night,) = nights.values()
    assert night.date == date(2026, 10, 19) and night.slept_min == 7 * 60 + 30


def test_a_bedtime_at_or_after_the_days_4am_start_is_still_the_night_before() -> None:
    """14 Nov: going to bed at or after 4am, when Friday's day starts, was filed as the new day's night: its morning's
    up went to the night before, and neither night had a sleep. A bed or done tap before noon is the night before."""
    for bed in ("2026-10-20T04:00", "2026-10-20T04:30", "2026-10-20T06:15"):
        nights = nights_from([mark("bed", bed), mark("up", "2026-10-20T12:30")], [], DAY_START)
        (night,) = nights.values()
        assert night.date == date(2026, 10, 19), bed
        assert night.bed is not None and night.up is not None and night.slept_min is not None


def test_done_with_work_at_4am_is_that_nights(n: list[int] = [100]) -> None:  # noqa: B006
    nights = nights_from([mark("done", "2026-10-20T04:10"), mark("bed", "2026-10-20T04:40")], [], DAY_START)
    (night,) = nights.values()
    assert night.date == date(2026, 10, 19) and night.done is not None and night.bed is not None


def test_a_bedtime_in_the_afternoon_is_that_days_own(n: list[int] = [200]) -> None:  # noqa: B006
    """A nap's not a bed tap, but a bed tap after noon is the coming night's, as before."""
    nights = nights_from([mark("bed", "2026-10-20T23:30")], [], DAY_START)
    assert list(nights) == [date(2026, 10, 20)]


def test_ready_is_the_tap_else_the_first_timer_after_waking() -> None:
    up = mark("up", "2026-10-20T08:00")
    timed = nights_from([up], [datetime(2026, 10, 20, 7, 0), datetime(2026, 10, 20, 9, 15)], DAY_START)
    assert timed[date(2026, 10, 19)].routine_min == 75  # the 7am timer was before waking: not this morning's
    tapped = nights_from([up, mark("ready", "2026-10-20T08:45")], [datetime(2026, 10, 20, 9, 15)], DAY_START)
    assert tapped[date(2026, 10, 19)].routine_min == 45


def test_done_with_work_is_the_tap_else_the_last_timer_stopped_before_bed() -> None:
    bed = mark("bed", "2026-10-20T00:30")
    ends = [datetime(2026, 10, 19, 18, 0), datetime(2026, 10, 19, 22, 45)]
    timed = nights_from([bed], [], DAY_START, ends)[date(2026, 10, 19)]
    assert (timed.done_from_timer, timed.wind_down_min) == (datetime(2026, 10, 19, 22, 45), 105)
    long_before = nights_from([bed], [], DAY_START, [datetime(2026, 10, 19, 18, 0)])[date(2026, 10, 19)]
    assert long_before.wind_down_min is None  # six hours before bed: not the end of the evening's work
    tapped = nights_from([mark("done", "2026-10-19T23:30"), bed], [], DAY_START, ends)[date(2026, 10, 19)]
    assert (tapped.done_from_timer, tapped.wind_down_min) == (None, 60)


def test_the_wind_down_is_learned_by_the_evenings_group() -> None:
    marks = []
    for n in range(5):  # Sunday to Thursday nights: done at 10:30pm, bed at 11:30pm
        evening = date(2026, 10, 18) + timedelta(days=n)
        marks += [mark("done", f"{evening}T22:30"), mark("bed", f"{evening}T23:30")]
    learned = learn(nights_from(marks, [], DAY_START).values(), least=4)
    assert learned.wind_down_min == {d: 60 for d in ("sun", "mon", "tue", "wed", "thu")}


def week(start: date, bed: str, up: str, ready: str | None = None, days: int = 7) -> list[Mark]:
    out = []
    for n in range(days):
        evening = start + timedelta(days=n)
        morning = evening + timedelta(days=1)
        bed_day = morning if bed < "12:00" else evening
        out += [mark("bed", f"{bed_day}T{bed}"), mark("up", f"{morning}T{up}")]
        if ready:
            out.append(mark("ready", f"{morning}T{ready}"))
    return out


def test_bedtimes_and_wake_times_are_learned_by_weekday_with_their_group_to_fall_back_on() -> None:
    marks = week(date(2026, 10, 18), "00:40", "08:10", "08:55")  # Sunday night to Saturday night
    learned = learn(nights_from(marks, [], DAY_START).values(), least=4)
    assert learned.bedtime["mon"] == "00:45" and learned.wake["tue"] == "08:15"  # to the quarter hour
    assert learned.routine_min["wed"] == 45 and learned.nights == 7
    # Two Friday and Saturday nights: under the four a weekend group needs, so nothing learned for them
    assert "fri" not in learned.bedtime and "sat" not in learned.wake


def test_learned_times_half_an_hour_off_are_offered_grouped() -> None:
    learned = learn(nights_from(week(date(2026, 10, 18), "00:40", "07:05"), [], DAY_START).values(), least=4)
    sleep = {d: {"bedtime": "23:30", "wake": "07:00"} for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}
    found = changes(learned, sleep)
    assert found == [Change(("mon", "tue", "wed", "thu", "sun"), "bedtime", "23:30", "00:45")]  # wake is 5 min off


def test_a_short_night_owes_what_it_fell_short_by() -> None:
    night = Night(date(2026, 10, 19), mark("bed", "2026-10-20T02:00"), mark("up", "2026-10-20T07:00"))
    assert shortfall_hours(night, 8 * 60) == 3.0
    assert shortfall_hours(Night(date(2026, 10, 19)), 8 * 60) == 0.0


def test_a_night_across_the_clocks_going_back_is_timed_in_real_minutes() -> None:
    # 1 Nov: done with work at 1:59 before the change and to bed at 3:53 after it read as 1 h 54 min of winding down.
    from friday.core.time import to_utc, to_zoned
    from friday.learn.sleep import Mark, nights_from

    york = "America/New_York"
    done = to_zoned(to_utc(datetime(2026, 11, 1, 1, 59), york), york)  # 1:59 EDT, the first time round
    bed = to_zoned(to_utc(datetime(2026, 11, 1, 3, 53), york), york)
    bed_early = to_zoned(to_utc(datetime(2026, 11, 1, 1, 30), york), york)  # 1:30 EDT
    up = to_zoned(to_utc(datetime(2026, 11, 1, 9, 30), york), york)
    night = nights_from([Mark(1, "done", done), Mark(2, "bed", bed), Mark(3, "up", up)], [], 4 * 60)[date(2026, 10, 31)]
    assert night.wind_down_min == 174 and night.slept_min == 337
    early = nights_from([Mark(2, "bed", bed_early), Mark(3, "up", up)], [], 4 * 60)[date(2026, 10, 31)]
    assert early.slept_min == 9 * 60  # 1:30 EDT to 9:30 EST: nine hours, not eight


# 23 Dec, the audit: back up in the night, the last "Going to bed" was kept with the day's first "I'm up", which came
# before it: a night with no sleep in it, "I'm up" offered all day and "Ready to work" never.


def night_with(*taps: tuple[str, str], starts: tuple[str, ...] = (), day_start: int = DAY_START) -> Night:
    """The night of Monday 19 Oct from its taps, each "HH:MM", of Tuesday but for those after noon."""

    def at(time: str) -> str:
        return f"2026-10-{19 if time >= '12:00' else 20}T{time}"

    marks = [mark(kind, at(time)) for kind, time in taps]
    return nights_from(marks, [datetime.fromisoformat(at(s)) for s in starts], day_start)[date(2026, 10, 19)]


def times(night: Night) -> tuple[str | None, str | None, str | None]:
    return tuple(m.at.strftime("%H:%M") if m else None for m in (night.bed, night.up, night.ready))  # type: ignore


def test_back_to_bed_the_morning_is_the_first_up_after_it() -> None:
    for up, bed in (("03:00", "04:10"), ("00:30", "01:30"), ("00:30", "01:00")):
        night = night_with(("bed", "23:00"), ("up", up), ("bed", bed), ("up", "08:00"), ("up", "08:05"))
        assert times(night) == (bed, "08:00", None) and night.slept_min is not None


def test_up_in_the_night_without_a_second_bed_tap_the_morning_is_the_mornings_up() -> None:
    night = night_with(("bed", "23:00"), ("up", "00:30"), ("up", "08:00"))
    assert times(night) == ("23:00", "08:00", None) and night.slept_min == 9 * 60  # it was 90 minutes


def test_up_before_the_day_starts_and_not_tapped_again_is_the_morning() -> None:
    assert times(night_with(("bed", "21:00"), ("up", "03:40"))) == ("21:00", "03:40", None)  # an early flight
    assert times(night_with(("bed", "23:00"), ("up", "06:00"), ("up", "08:00"))) == ("23:00", "06:00", None)


def test_asleep_again_there_is_no_morning_yet() -> None:
    night = night_with(("bed", "23:00"), ("up", "03:00"), ("ready", "03:10"), ("bed", "04:10"))
    assert times(night) == ("04:10", None, None) and night.slept_min is None


def test_ready_is_the_first_after_that_up() -> None:
    taps = (("bed", "23:00"), ("up", "03:00"), ("ready", "03:15"), ("bed", "04:10"), ("up", "08:00"))
    assert night_with(*taps).routine_min is None  # not five hours before it
    assert night_with(*taps, ("ready", "08:40")).routine_min == 40
    assert night_with(*taps, starts=("03:20", "09:00")).routine_min == 60


def test_a_ready_tapped_before_the_only_up_still_shows() -> None:
    """Taps corrected out of order: seen in Insights, where the times can be put right."""
    assert times(night_with(("bed", "23:00"), ("ready", "07:50"), ("up", "08:00"))) == ("23:00", "08:00", "07:50")
