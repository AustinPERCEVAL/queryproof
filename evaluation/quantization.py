"""Compare the greedy drafts in several agent traces. The first trace is the reference.

    uv run python -m evaluation.quantization --name quantization \\
        F:/queryproof-data/agent/agent-val.jsonl F:/queryproof-data/agent/greedy-val-q4_k_m.jsonl
"""

import argparse
import json
from pathlib import Path

from evaluation.calibration import replay, summarize
from evaluation.run_eval import ROOT


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("traces", type=Path, nargs="+")
    parser.add_argument("--name", required=True, help="name of the file in results/")
    args = parser.parse_args()
    report, reference = {}, None
    for path in args.traces:
        settings, *lines = map(json.loads, path.read_text(encoding="utf-8").splitlines())
        answers = {line["question_id"]: replay(line, 0, 0) for line in lines}
        reference = reference or answers
        if answers.keys() != reference.keys():
            parser.error(f"{path} covers other questions than the first trace")
        summary = summarize([answers[q] for q in reference], list(reference.values()))
        report[settings["model"]] = {"settings": settings, "greedy": summary}
        for metric in ("official", "strict"):
            change = summary[metric]["against_greedy"]
            low, high = change["interval"]
            print(
                f"{settings['model']} {metric}: {summary[metric]['accuracy']:.1%} "
                f"({change['difference']:+.1%}, {low:+.1%} to {high:+.1%}, "
                f"{change['fixed']} fixed, {change['broken']} broken, p = {change['p_value']:.3f})"
            )
        print(f"  ran {summary['answered']:.1%}, seconds {summary['seconds']}")
    output = ROOT / "results" / f"{args.name}.json"
    output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("saved", output)


if __name__ == "__main__":
    main()
