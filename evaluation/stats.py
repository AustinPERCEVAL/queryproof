"""Confidence intervals and paired tests, and a command to compare two saved runs.

    uv run python -m evaluation.stats results/base.json results/sft.json

Intervals treat questions as independent. Questions about the same database are related, so
the true uncertainty for a new database is larger. Report accuracy per database as well.
"""

import argparse
import json
import math
import random
from pathlib import Path

RESAMPLES = 10_000


def accuracy_interval(correct: list[bool]) -> tuple[float, float]:
    """95% bootstrap interval for the share of correct answers."""
    generator, n = random.Random(0), len(correct)  # noqa: S311 - statistics, not security
    share = sum(correct) / n
    # Resampling yes/no outcomes is the same as drawing from a binomial distribution.
    return _middle_95([generator.binomialvariate(n, share) / n for _ in range(RESAMPLES)])


def paired_comparison(before: list[bool], after: list[bool]) -> dict:
    """Accuracy change on the same questions, with a 95% bootstrap interval and McNemar test."""
    n = len(before)
    fixed = sum(not b and a for b, a in zip(before, after, strict=True))
    broken = sum(b and not a for b, a in zip(before, after, strict=True))
    generator, differences = random.Random(0), []  # noqa: S311
    for _ in range(RESAMPLES):
        gains = generator.binomialvariate(n, fixed / n)
        losses = generator.binomialvariate(n - gains, broken / (n - fixed)) if n > fixed else 0
        differences.append((gains - losses) / n)
    return {
        "difference": (fixed - broken) / n,
        "interval": _middle_95(differences),
        "fixed": fixed,
        "broken": broken,
        "p_value": mcnemar(fixed, broken),
    }


def mcnemar(fixed: int, broken: int) -> float:
    """Exact two-sided McNemar test on the questions where the two systems disagree."""
    n = fixed + broken
    tail = sum(math.comb(n, k) for k in range(min(fixed, broken) + 1))
    return min(1.0, 2 * tail / 2**n)


def _middle_95(samples: list[float]) -> tuple[float, float]:
    samples.sort()
    return samples[int(0.025 * len(samples))], samples[int(0.975 * len(samples)) - 1]


def compare_runs(before: dict, after: dict) -> dict:
    predictions = [{p["question_id"]: p for p in run["predictions"]} for run in (before, after)]
    splits = {run["settings"]["split"] for run in (before, after)}
    if len(splits) != 1 or predictions[0].keys() != predictions[1].keys():
        raise ValueError("Runs cover different questions, so they cannot be compared")
    return {
        metric: paired_comparison(
            *([run[question][metric] for question in predictions[0]] for run in predictions)
        )
        for metric in ("official", "strict")
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    runs = [json.loads(path.read_text(encoding="utf-8")) for path in (args.before, args.after)]
    for metric, result in compare_runs(*runs).items():
        low, high = result["interval"]
        print(
            f"{metric}: {result['difference']:+.1%} (95% CI {low:+.1%} to {high:+.1%}), "
            f"{result['fixed']} fixed, {result['broken']} broken, p = {result['p_value']:.4f}"
        )


if __name__ == "__main__":
    main()
