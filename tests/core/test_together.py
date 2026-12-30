"""Work done side by side where a program can have threads, one after another where it can't (25 Dec, change 1: Friday
in a browser)."""

import threading

import pytest

from friday.core import together


def no_thread(self: threading.Thread) -> None:
    raise RuntimeError("can't start new thread")


@pytest.mark.parametrize("threads", [True, False])
@pytest.mark.parametrize("at_once", [1, 2, 9])
def test_the_answers_come_in_the_order_asked(monkeypatch: pytest.MonkeyPatch, threads: bool, at_once: int) -> None:
    monkeypatch.setattr(together, "THREADS", threads)
    assert together.side_by_side(lambda n: n * n, iter(range(5)), at_once) == [0, 1, 4, 9, 16]
    assert together.side_by_side(str, [], at_once) == []


def test_two_really_run_at_once_and_never_more_than_asked() -> None:
    both = threading.Barrier(2, timeout=10)  # passed only by two at the same time
    together.side_by_side(lambda _: both.wait(), range(2), 2)
    under_way, most, lock = [0], [0], threading.Lock()

    def one(_: int) -> None:
        with lock:
            under_way[0] += 1
            most[0] = max(most[0], under_way[0])
        with lock:
            under_way[0] -= 1

    together.side_by_side(one, range(40), 2)
    assert most[0] <= 2


def test_none_is_started_where_there_are_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(threading.Thread, "start", no_thread)
    with pytest.raises(RuntimeError):
        together.side_by_side(str, [1, 2], 2)
    monkeypatch.setattr(together, "THREADS", False)
    assert together.side_by_side(str, [1, 2], 2) == ["1", "2"]


def test_one_alone_needs_no_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(threading.Thread, "start", no_thread)
    assert together.side_by_side(str, [1, 2], 1) == ["1", "2"] and together.side_by_side(str, [1], 8) == ["1"]


@pytest.mark.parametrize("threads", [True, False])
def test_what_goes_wrong_in_one_is_said(monkeypatch: pytest.MonkeyPatch, threads: bool) -> None:
    monkeypatch.setattr(together, "THREADS", threads)
    with pytest.raises(ZeroDivisionError):
        together.side_by_side(lambda n: 1 // n, [1, 0], 2)


def test_a_browser_is_a_place_without() -> None:
    assert together.can_have_threads("darwin") and together.can_have_threads("linux")
    assert not together.can_have_threads("emscripten") and not together.can_have_threads("wasi")
