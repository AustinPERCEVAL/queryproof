import pytest

from evaluation.stats import accuracy_interval, compare_runs, mcnemar, paired_comparison


def test_interval_matches_theory():
    low, high = accuracy_interval([True] * 250 + [False] * 250)
    assert low == pytest.approx(0.456, abs=0.004)  # 0.5 -/+ 1.96 * sqrt(0.25 / 500)
    assert high == pytest.approx(0.544, abs=0.004)
    assert accuracy_interval([True] * 10) == (1.0, 1.0)


def test_mcnemar_matches_hand_calculation():
    assert mcnemar(0, 0) == 1.0
    assert mcnemar(5, 5) == 1.0
    assert mcnemar(8, 1) == pytest.approx(2 * (1 + 9) / 2**9)
    assert mcnemar(1, 8) == mcnemar(8, 1)


def test_paired_comparison():
    before = [True] * 40 + [False] * 60
    after = [True] * 35 + [False] * 5 + [True] * 20 + [False] * 40
    result = paired_comparison(before, after)
    assert (result["fixed"], result["broken"]) == (20, 5)
    assert result["difference"] == pytest.approx(0.15)
    low, high = result["interval"]  # Standard error: sqrt((0.25 - 0.15**2) / 100) = 0.0477
    assert low == pytest.approx(0.0565, abs=0.012)
    assert high == pytest.approx(0.2435, abs=0.012)
    assert paired_comparison([False] * 3, [True] * 3)["difference"] == 1


def test_runs_on_different_questions_are_not_compared():
    def run(*question_ids):
        predictions = [{"question_id": q, "official": True, "strict": True} for q in question_ids]
        return {"settings": {"split": "validation"}, "predictions": predictions}

    assert compare_runs(run(1, 2), run(2, 1))["strict"]["difference"] == 0
    with pytest.raises(ValueError, match="different questions"):
        compare_runs(run(1, 2), run(1, 3))
