"""Build the final tables from saved predictions, one table for each test set.

    uv run python -m evaluation.report

Reads `results/final-predictions.json` and writes `results/final.json` and `results/final.md`.
After new runs of `evaluation.run_agent`, add `--traces F:/queryproof-data/agent` to collect the
predictions from their traces first. Nothing here is fitted: the confidence formula and the
threshold come from `queryproof.agent`, where they were set on validation.
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from evaluation.calibration import calibration_error, probability, replay, risk_coverage, summarize
from evaluation.run_eval import ROOT
from evaluation.stats import accuracy_interval, paired_comparison
from queryproof.agent import INTERCEPT, REPAIRS, SAMPLES, SLOPE, THRESHOLD

RESULTS = ROOT / "results"
SPLITS = {
    "dev": "BIRD dev, standard release of 2025-11-06",
    "test": "BIRD Mini-Dev, corrected release of 2026",
}
# Row: (trace, samples, repairs, label, row it is compared with).
ROWS = {
    "base": ("base-q8_0", 0, 0, "Base model", None),
    "sft": ("agent-q8_0", 0, 0, "+ fine-tuning (SFT)", "base"),
    "repair": ("agent-q8_0", 0, 2, "SFT + repair", "sft"),
    "voting": ("agent-q8_0", SAMPLES, 0, "SFT + voting", "sft"),
    "voting+repair": ("agent-q8_0", SAMPLES, 2, "SFT + voting + repair", "voting"),
    "app": ("agent-q5_k_m", SAMPLES, REPAIRS, "SFT + voting, Q5 (the app)", "voting"),
}
SHIPPED = "app"
# Electricity only. The GPU's draw was read during the runs; the other two are assumptions.
OTHER_WATTS = 45
RUPEES_PER_KWH = 8


def collect(folder: Path) -> dict:
    """Read what each row would have answered out of the traces."""
    collected = {}
    for split in SPLITS:
        collected[split] = {"runs": {}, "rows": {}}
        for row, (trace, samples, repairs, *_) in ROWS.items():
            path = folder / f"final-{split}-{trace}.jsonl"
            settings, *lines = map(json.loads, path.read_text(encoding="utf-8").splitlines())
            expected = questions(folder.parent, split)
            if settings["split"] != split or [line["question_id"] for line in lines] != expected:
                raise ValueError(f"{path} does not cover every question of {split} once, in order")
            collected[split]["runs"][trace] = settings
            collected[split]["rows"][row] = [
                {key: line[key] for key in ("question_id", "db_id", "difficulty")}
                | {k: round(v, 4) if isinstance(v, float) else v for k, v in answer.items()}
                for line in lines
                for answer in [replay(line, samples, repairs)]
            ]
    return collected


def questions(data_dir: Path, split: str) -> list:
    text = (data_dir / "questions" / f"{split}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line)["question_id"] for line in text.splitlines()]


def analyse(rows: dict[str, list[dict]], gpu_watts: float) -> dict:
    report = {}
    for row, (_, _, _, label, reference) in ROWS.items():
        answers = rows[row]
        report[row] = {"label": label} | summarize(answers, rows[reference or row])
        for metric in ("official", "strict"):
            change = report[row][metric].pop("against_greedy")
            report[row][metric]["change"] = change if reference else None
        mean = sum(answer["seconds"] for answer in answers) / len(answers)
        report[row]["compared_with"] = reference
        report[row]["seconds"]["mean"] = round(mean, 2)
        kwh = mean * 1000 / 3600 * (gpu_watts + OTHER_WATTS) / 1000
        report[row]["rupees_per_1000"] = round(kwh * RUPEES_PER_KWH, 1)
    report[SHIPPED]["declining"] = {m: declining(rows[SHIPPED], m) for m in ("official", "strict")}
    for group in ("db_id", "difficulty"):
        report[SHIPPED][f"by_{group}"] = breakdown(rows, group)
    return report


def declining(answers: list[dict], metric: str) -> dict:
    """How the app does when it may decline, with the settings chosen on validation."""
    scores = [answer["agreement"] for answer in answers]
    correct = [answer[metric] for answer in answers]
    # Agreement is saved with 4 decimals, so leave room for the rounding.
    kept = [y for x, y in zip(scores, correct, strict=True) if x >= THRESHOLD - 1e-3]
    refused = [y for x, y in zip(scores, correct, strict=True) if x < THRESHOLD - 1e-3]
    confidence = [probability(x, SLOPE, INTERCEPT) if x else 0.0 for x in scores]
    curve = risk_coverage(scores, correct)
    return {
        "coverage": len(kept) / len(answers),
        "answered": len(kept),
        "accuracy": sum(kept) / len(kept) if kept else None,
        "interval": accuracy_interval(kept) if kept else None,
        "accuracy_if_not_declined": sum(refused) / len(refused) if refused else None,
        "calibration_error": calibration_error(confidence, correct),
        "area_under_risk_coverage": sum(curve) / len(curve),
        "area_if_random": curve[-1],
    }


def breakdown(rows: dict[str, list[dict]], group: str) -> dict:
    members = defaultdict(list)
    for base, app in zip(rows["base"], rows[SHIPPED], strict=True):
        members[app[group] or "not labelled"].append((base["official"], app["official"]))
    return {
        name: {
            "questions": len(pairs),
            "base": sum(base for base, _ in pairs) / len(pairs),
            "app": sum(app for _, app in pairs) / len(pairs),
            "change": paired_comparison(*map(list, zip(*pairs, strict=True))),
        }
        for name, pairs in sorted(members.items())
    }


def percent(share: float | None, sign: str = "") -> str:
    return "none" if share is None else f"{100 * share:{sign}.1f}"


def span(interval: tuple[float, float] | None, sign: str = "") -> str:
    return " to ".join(percent(end, sign) for end in interval) if interval else "none"


def tables(final: dict) -> str:
    text = ["# Final evaluation", "", final["note"], ""]
    for split, report in final["splits"].items():
        rows, count = report["rows"], report["questions"]
        text += [f"## {SPLITS[split]} ({count:,} questions)", ""]
        text += [
            "| System | Official % | 95% CI | Strict % | Change, official | p | p50 s | p95 s"
            " | Rs per 1,000 |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for row in rows.values():
            official, change = row["official"], row["official"]["change"]
            compared = (
                ""
                if change is None
                else (
                    f"{percent(change['difference'], '+')} ({span(change['interval'], '+')})"
                    f" vs {rows[row['compared_with']]['label']}"
                )
            )
            text.append(
                f"| {row['label']} | {percent(official['accuracy'])} | {span(official['interval'])}"
                f" | {percent(row['strict']['accuracy'])} | {compared}"
                f" | {'' if change is None else p_value(change['p_value'])}"
                f" | {row['seconds']['p50']:.1f} | {row['seconds']['p95']:.1f}"
                f" | {row['rupees_per_1000']:.1f} |"
            )
        text += ["", "When the app may decline (8 of 9 queries must agree):", ""]
        text += [
            "| Score | Answered % | Right among answered % | 95% CI | Right among declined %"
            " | Calibration error |",
            "|---|---|---|---|---|---|",
        ]
        for metric, d in rows[SHIPPED]["declining"].items():
            text.append(
                f"| {metric} | {percent(d['coverage'])} | {percent(d['accuracy'])}"
                f" | {span(d['interval'])} | {percent(d['accuracy_if_not_declined'])}"
                f" | {d['calibration_error']:.3f} |"
            )
        for group, title in (("db_id", "Database"), ("difficulty", "Difficulty")):
            text += ["", f"| {title} | Questions | Base % | App % |", "|---|---|---|---|"]
            text += [
                f"| {name} | {g['questions']} | {percent(g['base'])} | {percent(g['app'])} |"
                for name, g in rows[SHIPPED][f"by_{group}"].items()
            ]
        text.append("")
    return "\n".join(text)


def p_value(p: float) -> str:
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def build(predictions: dict) -> dict:
    return {
        "note": (
            "Official is BIRD's execution accuracy. Strict also checks repeated rows and, where"
            " the question asks for an order, row order. The two test sets must not be compared"
            " with each other or with other releases. GRPO was only piloted, so it has no row."
            f" Times are for one question at a time on {predictions['hardware']}. Cost is"
            f" electricity only: {predictions['gpu_watts']} W measured for the GPU, plus"
            f" {OTHER_WATTS} W for the rest of the laptop and Rs {RUPEES_PER_KWH} per kWh, both"
            " assumed. Rows with fewer queries are read out of the full agent run, stopping"
            " earlier, so the times of the two repair rows are upper bounds. Intervals"
            " treat questions as independent, which understates the"
            " uncertainty for a new database."
        ),
        "splits": {
            split: {
                "questions": len(saved["rows"][SHIPPED]),
                "runs": saved["runs"],
                "rows": analyse(saved["rows"], predictions["gpu_watts"]),
            }
            for split, saved in predictions["splits"].items()
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--traces", type=Path, help="folder with traces, to collect them again")
    parser.add_argument("--gpu-watts", type=float, help="mean draw measured during the runs")
    args = parser.parse_args()
    saved = RESULTS / "final-predictions.json"
    if args.traces:
        if not args.gpu_watts:
            parser.error("--traces also needs --gpu-watts")
        predictions = {
            "hardware": (
                "an RTX 3050 Ti Laptop GPU with 4 GB, in the laptop's quiet power mode and"
                " slowed by its heat limit"
            ),
            "gpu_watts": args.gpu_watts,
            "splits": collect(args.traces),
        }
        saved.write_text(json.dumps(predictions) + "\n", encoding="utf-8", newline="\n")
    final = build(json.loads(saved.read_text(encoding="utf-8")))
    for name, text in (("final.json", json.dumps(final, indent=1)), ("final.md", tables(final))):
        (RESULTS / name).write_text(text.rstrip() + "\n", encoding="utf-8", newline="\n")
    print(tables(final))


if __name__ == "__main__":
    main()
