import math
import random

import pytest

from evaluation.calibration import (
    calibration_error,
    choose_threshold,
    fit_logistic,
    leave_one_database_out,
    probability,
    repair_outcomes,
    replay,
    risk_coverage,
)


def attempt(group, official=False):
    return {"group": group, "official": official, "strict": official}


LINE = {
    "candidates": [
        [attempt(None), attempt(0)],
        [attempt(1, True)],
        [attempt(None), attempt(None), attempt(1, True)],
        [attempt(0)],
    ],
    "seconds": {"greedy": 1, "sample": 2, "execute": 0.5, "repair_1": 4, "repair_2": 8},
}


@pytest.mark.parametrize(
    ("samples", "repairs", "official", "agreement", "seconds"),
    [
        (0, 0, False, 0, 1.5),
        (0, 2, False, 1, 5.5),  # The second repair round was for another candidate.
        (1, 0, True, 1 / 2, 3.5),
        (3, 0, True, 1 / 4, 3.5),  # A tie between groups 1 and 0 goes to the earlier candidate.
        (3, 1, False, 2 / 4, 7.5),
        (3, 2, False, 2 / 4, 15.5),
    ],
)
def test_replay(samples, repairs, official, agreement, seconds):
    answer = replay(LINE, samples, repairs)
    assert (answer["official"], answer["agreement"]) == (official, agreement)
    assert answer["seconds"] == seconds


def test_repair_outcomes():
    assert repair_outcomes([LINE], 3) == {
        "failed": 2,
        "runs_after_repair": 2,
        "correct_after_repair": 1,
    }


def test_logistic_recovers_known_probabilities():
    generator = random.Random(0)  # noqa: S311
    scores = [generator.random() for _ in range(20_000)]
    correct = [generator.random() < probability(x, 4, -2) for x in scores]
    slope, intercept = fit_logistic(scores, correct)
    assert math.isclose(slope, 4, abs_tol=0.3) and math.isclose(intercept, -2, abs_tol=0.2)
    fitted = [probability(x, slope, intercept) for x in scores]
    assert calibration_error(fitted, correct) < 0.02
    assert calibration_error([1.0] * 4, [True, True, False, False]) == 0.5


def test_logistic_survives_perfect_separation():
    slope, _ = fit_logistic([0.0, 1.0] * 10, [False, True] * 10)
    assert math.isfinite(slope) and slope > 0


def test_risk_coverage_averages_ties():
    assert risk_coverage([1, 1, 0.5], [True, False, False]) == pytest.approx([0.5, 0.5, 2 / 3])
    assert risk_coverage([0.5, 1, 1], [False, False, True]) == pytest.approx([0.5, 0.5, 2 / 3])


def test_threshold():
    scores, correct = [1, 1, 0.5, 0.5, 0], [True, True, True, False, False]
    assert choose_threshold(scores, correct, 0.75) == 0.5
    assert choose_threshold(scores, correct, 0.9) == 1
    assert choose_threshold([1, 0], [False, True], 0.5) is None


def test_held_out_fits_never_see_their_own_database():
    lines = [{"db_id": name} for name in "aabbc"]
    seen = leave_one_database_out(lines, lambda train: lambda i: train)
    assert seen == [[2, 3, 4], [2, 3, 4], [0, 1, 4], [0, 1, 4], [0, 1, 2, 3]]
