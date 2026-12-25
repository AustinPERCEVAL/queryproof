"""Turn agent traces into an ablation, a confidence score and a threshold for declining.

    uv run python -m evaluation.calibration F:/queryproof-data/agent/agent-val.jsonl \\
        --name agent-val

Smaller agents are read out of one run with every part switched on: fewer samples means using
the first ones, and fewer repairs means stopping earlier. Times for fewer samples are
therefore upper bounds. Confidence is fitted on validation, and checked by leaving out one
database at a time. Writes `results/<name>.json`.
"""

import argparse
import json
import math
import statistics
from collections.abc import Callable
from itertools import groupby
from pathlib import Path

from evaluation.run_eval import ROOT
from evaluation.stats import accuracy_interval, paired_comparison
from queryproof.agent import REPAIRS, SAMPLES, vote

TARGET = 0.8  # Accuracy wanted among answered questions, fixed before seeing any agent result.
BINS = 10


def replay(line: dict, samples: int, repairs: int) -> dict:
    """What the agent would have answered with fewer samples or repairs."""
    candidates = [attempts[: repairs + 1] for attempts in line["candidates"][: samples + 1]]
    groups = vote([attempts[-1]["group"] for attempts in candidates])
    best = candidates[groups[0][0]][-1] if groups else None
    rounds = max(map(len, candidates), default=1) - 1
    parts = ["greedy", "execute", *(["sample"] if samples else [])]
    parts += [f"repair_{i + 1}" for i in range(rounds)]
    return {
        "official": bool(best and best["official"]),
        "strict": bool(best and best["strict"]),
        "answered": best is not None,
        "agreement": len(groups[0]) / len(candidates) if groups else 0.0,
        "seconds": sum(line["seconds"].get(part, 0.0) for part in parts),
    }


def summarize(answers: list[dict], baseline: list[dict]) -> dict:
    seconds = statistics.quantiles([a["seconds"] for a in answers], n=20, method="inclusive")
    summary = {
        "answered": sum(a["answered"] for a in answers) / len(answers),
        "seconds": {"p50": round(seconds[9], 2), "p95": round(seconds[18], 2)},
    }
    for metric in ("official", "strict"):
        correct = [a[metric] for a in answers]
        summary[metric] = {
            "accuracy": sum(correct) / len(correct),
            "interval": accuracy_interval(correct),
            "against_greedy": paired_comparison([a[metric] for a in baseline], correct),
        }
    return summary


def repair_outcomes(lines: list[dict], samples: int) -> dict:
    """What became of first attempts that failed."""
    failed = [
        attempts
        for line in lines
        for attempts in line["candidates"][: samples + 1]
        if attempts[0]["group"] is None
    ]
    return {
        "failed": len(failed),
        "runs_after_repair": sum(a[-1]["group"] is not None for a in failed),
        "correct_after_repair": sum(a[-1]["official"] for a in failed),
    }


def fit_logistic(scores: list[float], correct: list[bool]) -> tuple[float, float]:
    """Slope and intercept of P(correct | score), by Newton's method with a tiny ridge."""
    slope = intercept = 0.0
    for _ in range(50):
        g0 = g1 = 0.0
        h00 = h11 = 1e-3
        h01 = 0.0
        g0 -= 1e-3 * intercept
        g1 -= 1e-3 * slope
        for x, y in zip(scores, correct, strict=True):
            p = probability(x, slope, intercept)
            w = p * (1 - p)
            g0 += y - p
            g1 += (y - p) * x
            h00 += w
            h01 += w * x
            h11 += w * x * x
        determinant = h00 * h11 - h01 * h01
        intercept += (h11 * g0 - h01 * g1) / determinant
        slope += (h00 * g1 - h01 * g0) / determinant
    return slope, intercept


def probability(score: float, slope: float, intercept: float) -> float:
    return 1 / (1 + math.exp(-(slope * score + intercept)))


def calibration_error(confidence: list[float], correct: list[bool]) -> float:
    """Expected calibration error over equally wide bins."""
    bins: dict[int, list] = {}
    for c, y in zip(confidence, correct, strict=True):
        bins.setdefault(min(int(c * BINS), BINS - 1), []).append((c, y))
    return sum(abs(sum(c - y for c, y in members)) for members in bins.values()) / len(correct)


def risk_coverage(scores: list[float], correct: list[bool]) -> list[float]:
    """Share wrong when answering the k surest questions, for k = 1 to n.

    Questions with the same score are taken in random order, so ties use their average.
    """
    wrong, count, curve = 0.0, 0, []
    ranked = sorted(zip(scores, correct, strict=True), key=lambda pair: -pair[0])
    for _, tied in groupby(ranked, key=lambda pair: pair[0]):
        tied = [not y for _, y in tied]
        share = sum(tied) / len(tied)
        for _ in tied:
            wrong, count = wrong + share, count + 1
            curve.append(wrong / count)
    return curve


def choose_threshold(scores: list[float], correct: list[bool], target: float) -> float | None:
    """Lowest score to answer at, so that answered questions reach the target accuracy."""
    for threshold in sorted(set(scores)):
        answered = [y for x, y in zip(scores, correct, strict=True) if x >= threshold]
        if threshold > 0 and sum(answered) / len(answered) >= target:
            return threshold
    return None


def leave_one_database_out(
    lines: list[dict], fit: Callable[[list[int]], Callable[[int], float]]
) -> list:
    """Apply `fit(training indexes)` to the questions of each database it did not see."""
    out = [None] * len(lines)
    for database in {line["db_id"] for line in lines}:
        held_out = [i for i, line in enumerate(lines) if line["db_id"] == database]
        apply = fit([i for i, line in enumerate(lines) if line["db_id"] != database])
        for i in held_out:
            out[i] = apply(i)
    return out


def selective(answers: list[dict], lines: list[dict], metric: str) -> dict:
    """Confidence, risk-coverage and threshold for one agent."""
    scores = [a["agreement"] for a in answers]
    correct = [a[metric] for a in answers]
    n = len(answers)

    def fit_confidence(train):
        model = fit_logistic([scores[i] for i in train], [correct[i] for i in train])
        return lambda i: probability(scores[i], *model)

    def fit_threshold(train):
        chosen = choose_threshold([scores[i] for i in train], [correct[i] for i in train], TARGET)
        return lambda i: chosen is not None and scores[i] >= chosen

    curve = risk_coverage(scores, correct)
    held_out = leave_one_database_out(lines, fit_confidence)
    kept = leave_one_database_out(lines, fit_threshold)
    kept_correct = [y for y, keep in zip(correct, kept, strict=True) if keep]
    threshold = choose_threshold(scores, correct, TARGET)
    answered = [y for x, y in zip(scores, correct, strict=True) if threshold and x >= threshold]
    slope, intercept = fit_logistic(scores, correct)
    levels = {}
    for level in sorted(set(scores)):
        members = [y for x, y in zip(scores, correct, strict=True) if x == level]
        levels[f"{level:.3f}"] = {"questions": len(members), "correct": sum(members)}
    return {
        "accuracy_at_coverage": {
            f"{share:.0%}": 1 - curve[round(share * n) - 1] for share in (1.0, 0.8, 0.6)
        },
        "area_under_risk_coverage": statistics.fmean(curve),
        "area_if_random": curve[-1],
        "logistic": {"slope": slope, "intercept": intercept},
        "calibration_error_raw_agreement": calibration_error(scores, correct),
        "calibration_error_held_out": calibration_error(held_out, correct),
        "threshold": threshold,
        "at_threshold": {
            "coverage": len(answered) / n,
            "accuracy": sum(answered) / len(answered) if answered else None,
        },
        "at_threshold_held_out": {
            "coverage": len(kept_correct) / n,
            "accuracy": sum(kept_correct) / len(kept_correct) if kept_correct else None,
        },
        "by_agreement": levels,
        "curve": [round(risk, 4) for risk in curve],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("traces", type=Path)
    parser.add_argument("--name", required=True, help="name of the file in results/")
    parser.add_argument("--samples", type=int, default=SAMPLES, help="samples in the final agent")
    parser.add_argument("--repairs", type=int, default=REPAIRS, help="repairs in the final agent")
    args = parser.parse_args()
    settings, *lines = map(json.loads, args.traces.read_text(encoding="utf-8").splitlines())
    if settings["split"] != "validation":
        parser.error("Confidence and the threshold may only be fitted on validation.")

    baseline = [replay(line, 0, 0) for line in lines]
    systems = {}
    for samples in sorted({0, 2, 4, 6, settings["samples"]}):
        for repairs in range(settings["repairs"] + 1):
            answers = [replay(line, samples, repairs) for line in lines]
            systems[f"samples={samples} repairs={repairs}"] = summarize(answers, baseline)

    final = [replay(line, args.samples, args.repairs) for line in lines]
    no_vote = [replay(line, 0, args.repairs) for line in lines]
    no_repair = [replay(line, args.samples, 0) for line in lines]
    all_repairs = [replay(line, args.samples, settings["repairs"]) for line in lines]
    comparisons = {
        f"{part} ({metric})": paired_comparison(
            [a[metric] for a in without], [a[metric] for a in with_part]
        )
        for part, without, with_part in (
            ("voting", no_vote, final),
            ("repair", no_repair, all_repairs),
        )
        for metric in ("official", "strict")
    }
    report = {
        "settings": settings,
        "questions": len(lines),
        "final": {"samples": args.samples, "repairs": args.repairs, "target": TARGET},
        "systems": systems,
        "added_by": comparisons,
        "repair_of_greedy_drafts": repair_outcomes(lines, 0),
        "repair_of_all_candidates": repair_outcomes(lines, args.samples),
        "out_of_time": sum(line["out_of_time"] for line in lines),
        "mean_completion_tokens": statistics.fmean(line["completion_tokens"] for line in lines),
        "selective": {m: selective(final, lines, m) for m in ("official", "strict")},
        "predictions": [
            {"question_id": line["question_id"], "db_id": line["db_id"], **a}
            for line, a in zip(lines, final, strict=True)
        ],
    }
    output = ROOT / "results" / f"{args.name}.json"
    output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    for name, s in systems.items():
        change = s["official"]["against_greedy"]
        print(
            f"{name}: official {s['official']['accuracy']:.1%} "
            f"({change['difference']:+.1%}, p = {change['p_value']:.4f}), "
            f"strict {s['strict']['accuracy']:.1%}, "
            f"p50 {s['seconds']['p50']} s, p95 {s['seconds']['p95']} s"
        )
    print("saved", output)


if __name__ == "__main__":
    main()
