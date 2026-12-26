"""Collect the numbers for the evaluation page from the files in `results/`."""

import json
from pathlib import Path

from queryproof.agent import THRESHOLD

VERSIONS = ("sft-plan-q8_0", "sft-plan-q5_k_m", "sft-plan-q4_k_m")


def load_report(folder: Path) -> dict:
    def read(name: str) -> dict:
        return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))

    def score(metrics: dict) -> dict:
        return {
            name: {key: metrics[name][key] for key in ("accuracy", "interval")}
            for name in ("official", "strict")
        }

    agent, quantized, speed = read("agent-val-q5_k_m"), read("quantization"), read("laptop-speed")
    tests = read("final")["splits"]
    votes = agent["final"]["samples"] + 1
    final = agent["systems"][f"samples={votes - 1} repairs={agent['final']['repairs']}"]

    # What happens at each vote threshold, from "always answer" to "only when all agree".
    levels = [
        (round(float(share) * votes), level["questions"], level["correct"])
        for share, level in agent["selective"]["official"]["by_agreement"].items()
    ]
    thresholds = []
    for needed in range(votes + 1):
        answered = sum(count for level, count, _ in levels if level >= needed)
        correct = sum(right for level, _, right in levels if level >= needed)
        thresholds.append(
            {
                "votes": needed,
                "coverage": answered / agent["questions"],
                "accuracy": correct / answered if answered else None,
            }
        )
    return {
        "votes": votes,
        "votes_needed": round(THRESHOLD * votes),
        "validation": {
            "questions": agent["questions"],
            "systems": [
                {"name": "Base model, before training"} | score(read("val-frozen-base")["metrics"]),
                {"name": "After fine-tuning"} | score(read("val-sft-plan")["metrics"]),
                {"name": "Smaller file (Q5), one query"}
                | score(quantized["sft-plan-q5_k_m"]["greedy"]),
                {"name": f"Smaller file (Q5), {votes} queries and a vote"} | score(final),
            ],
            "seconds": final["seconds"],
            "thresholds": thresholds,
        },
        "tests": [
            {
                "name": name,
                "questions": tests[split]["questions"],
                "base": score(tests[split]["rows"]["base"]),
                "app": score(app := tests[split]["rows"]["app"]),
                "seconds": app["seconds"],
                "declining": app["declining"]["official"],
            }
            for name, split in (("BIRD dev", "dev"), ("BIRD Mini-Dev 2026", "test"))
        ],
        "versions": [
            {"name": name.removeprefix("sft-plan-").upper()}
            | {
                key: speed["models"][name][key]
                for key in ("file_mb", "gpu_mib_peak", "tokens_per_second")
            }
            | {"accuracy": quantized[name]["greedy"]["official"]["accuracy"]}
            for name in VERSIONS
        ],
    }
