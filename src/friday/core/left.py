"""What's left of work under way (change 7, 24 Dec), from how long it was guessed to take, the time so far and how much
you say is done. Kept here, not with the guess itself (estimate/lengths.py), as the planner plans by it too. Pure."""

import math
from dataclasses import dataclass

CHANCE = 0.5  # how far apart two of the same are, in log minutes: twice in three times within ×1.6
TWO_IN_THREE = 0.97  # standard deviations each way
SHARE_OFF = 0.1  # how far off "half done" tends to be


@dataclass(frozen=True)
class Range:
    middle: float
    low: float
    high: float  # two times in three it takes between `low` and `high`


def still_to_do(guess: Range, worked: float, share: float | None = None, said_at: float | None = None) -> Range:
    """What's left of work timed for `worked` minutes, `share` of it done as you say (None: you haven't), said once
    `said_at` of them were (None: now). The time so far over its share is one more thing known of the whole, the surer
    the more is done; and however long it was guessed to take, it takes longer than it has already, so past the guess
    something is still left. Said with nothing timed, that share of the guess is done."""
    if share is not None and share >= 1:
        return Range(0.0, 0.0, 0.0)
    said_at = worked if said_at is None else said_at
    middle, each_way = math.log(guess.middle), math.log(guess.high / guess.low) / 2
    if share and said_at > 0:
        share = max(share, 0.01)
        said = TWO_IN_THREE * math.hypot(SHARE_OFF / share, CHANCE * (1 - share))  # that share, and the rest's pace
        trust = each_way**2 / (each_way**2 + said**2)
        middle, each_way = middle + trust * (math.log(said_at / share) - middle), each_way * math.sqrt(1 - trust)
    elif share:
        middle += math.log(1 - share)
    # Log-logistic: its middle and its range as guessed, and the longer it has run past them, the longer it may yet.
    scale = each_way / math.log(5)
    past = (math.log(worked) - middle) / scale if worked > 0 else -math.inf
    log_left = -(max(past, 0.0) + math.log1p(math.exp(-abs(past))))  # the log of the chance it takes longer than now

    def left(chance: float) -> float:
        """What's left at most, with this much chance."""
        longer = log_left + math.log(1 - chance)
        return max(math.exp(middle + scale * (math.log1p(-math.exp(longer)) - longer)) - worked, 0.0)

    return Range(left(1 / 2), left(1 / 6), left(5 / 6))
