"""Record real questions, step by step, for the "How it works" page.

    uv run python -m evaluation.example --databases F:/queryproof-data/train_databases \\
        --base-url http://127.0.0.1:8080/v1 --model sft-plan-q5_k_m

Needs the model server, started as for the web app. Writes `web/examples.json`. The questions are
from the validation databases that the app offers, never from a test set.
"""

import argparse
import json
from functools import partial
from pathlib import Path

from evaluation.run_eval import ROOT
from queryproof import agent
from queryproof.api import describe
from queryproof.linking import find_values
from queryproof.llm import complete
from queryproof.prompt import build_prompt
from queryproof.sandbox import Sandbox

# (database, number of the example in configs/databases.json)
QUESTIONS = [("retail_world", 2), ("college_completion", 0)]


def record(database: Path, entry: dict, example: dict, model: agent.Model) -> dict:
    question, hint = example["question"], example.get("hint", "")
    with Sandbox() as sandbox:
        answer = agent.answer(database, question, hint, model, sandbox)
    found = find_values(database, f"{question} {hint}")
    return {
        "database": entry["title"],
        "question": question,
        "hint": hint,
        "values": [
            {"table": table, "column": column, "values": values}
            for (table, column), values in found.items()
        ],
        "prompt": build_prompt(database, question, hint)[-1]["content"],
        "reply": describe(answer) | {"total_seconds": sum(answer.seconds.values())},
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--databases", type=Path, required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    catalog = json.loads((ROOT / "configs" / "databases.json").read_text(encoding="utf-8"))
    model = partial(complete, args.base_url, args.model)
    examples = []
    for name, number in QUESTIONS:
        path = args.databases / name / f"{name}.sqlite"
        entry = catalog[name]
        examples.append(record(path, entry, entry["examples"][number], model))
        reply = examples[-1]["reply"]
        print(name, reply["status"], reply["votes"], "of", reply["planned"])
    text = json.dumps(examples, indent=1, ensure_ascii=False) + "\n"
    (ROOT / "web" / "examples.json").write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
