"""The screen tests' clock (tests/phone/demo.py shift_to_screen): the shift lands the Mac's and the phone's clocks on
the screen's moment or just after it, never in the minute before (13 Dec: rounded down, a run that reached its first
screen test within a minute saw "Now, 1:59pm" where the tests mean 2pm)."""

from datetime import datetime, timedelta

import pytest

from tests.phone import demo
from tests.phone.demo import SCREEN, shift_to_screen


def frozen_at(moment: datetime) -> type[datetime]:
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[no-untyped-def,override]
            return moment

    return Frozen


@pytest.mark.parametrize("seconds_before", [0, 1, 30, 59, 60, 61, 3600 + 59])
def test_the_shift_lands_at_its_moment_or_just_after(monkeypatch: pytest.MonkeyPatch, seconds_before: int) -> None:
    real = SCREEN[1] - timedelta(seconds=seconds_before)
    monkeypatch.setattr(demo, "datetime", frozen_at(real))
    shifted = real + timedelta(minutes=shift_to_screen())
    assert SCREEN[1] <= shifted < SCREEN[1] + timedelta(minutes=1)
