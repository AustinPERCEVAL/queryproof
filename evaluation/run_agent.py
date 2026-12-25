"""Run the agent on validation, dev or test questions and score every attempt it made.

    uv run python -m evaluation.run_agent --data-dir F:/queryproof-data --name agent-val \\
        --base-url http://localhost:8080/v1 --model qwen --revision <file hash>

Questions run one at a time, so the times are what one user would see. Traces go to
`agent/<name>.jsonl` in the data directory, and an interrupted run continues from them.
`evaluation.calibration` turns traces into results.
"""

import argparse
import json
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from evaluation.run_eval import DATABASES, git
from queryproof import agent
from queryproof.compare import is_ordered, official_match, strict_match
from queryproof.llm import complete
from queryproof.sandbox import BENCHMARK_TIMEOUT, Sandbox


def trace(row: dict, answer: agent.Answer, gold) -> dict:
    """Describe an answer without its rows. Attempts with equal results share a `group`."""
    groups: dict = {None: None}
    ordered = is_ordered(row["SQL"])

    def describe(attempt: agent.Attempt) -> dict:
        key = agent.result_key(attempt.result)
        return {
            "sql": attempt.sql,
            "status": attempt.result.status if attempt.sql else "no_sql",
            "message": attempt.result.message,
            "group": groups.setdefault(key, len(groups) - 1),
            "empty": key is not None and not attempt.result.rows,
            "official": official_match(attempt.result, gold),
            "strict": strict_match(attempt.result, gold, ordered=ordered),
        }

    return {
        "question_id": row["question_id"],
        "db_id": row["db_id"],
        "difficulty": row.get("difficulty"),
        "candidates": [[describe(a) for a in attempts] for attempts in answer.candidates],
        "completion_tokens": answer.completion_tokens,
        "out_of_time": answer.out_of_time,
        "seconds": {name: round(value, 3) for name, value in answer.seconds.items()},
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--split", choices=DATABASES, default="validation")
    parser.add_argument("--name", required=True, help="name of the trace file")
    parser.add_argument("--base-url", required=True, help="server address ending in /v1")
    parser.add_argument("--model", required=True, help="model name on the server")
    parser.add_argument("--revision", required=True, help="exact weights: commit or file hash")
    parser.add_argument("--samples", type=int, default=agent.SAMPLES)
    parser.add_argument("--repairs", type=int, default=agent.REPAIRS)
    parser.add_argument("--budget", type=float, default=agent.BUDGET_SECONDS)
    parser.add_argument("--limit", type=int, help="first N questions, validation only")
    args = parser.parse_args()
    if args.split != "validation" and args.limit:
        parser.error("Use validation for partial runs.")

    path = args.data_dir / "agent" / f"{args.name}.jsonl"
    path.parent.mkdir(exist_ok=True)
    settings = {
        "split": args.split,
        "model": args.model,
        "revision": args.revision,
        "samples": args.samples,
        "repairs": args.repairs,
        "budget": args.budget,
        "temperature": agent.TEMPERATURE,
        "max_tokens": agent.MAX_TOKENS,
        "query_seconds": agent.QUERY_SECONDS,
    }
    if path.exists():
        lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        if any(lines[0][key] != value for key, value in settings.items()):
            parser.error(f"{path} was made with other settings. Choose another --name.")
    else:
        lines = [
            settings
            | {
                "started": datetime.now(UTC).isoformat(timespec="seconds"),
                "commit": git("rev-parse", "HEAD"),
                "uncommitted_changes": bool(git("status", "--porcelain")),
            }
        ]
        path.write_text(json.dumps(lines[0]) + "\n", encoding="utf-8", newline="\n")

    done = {line["question_id"] for line in lines[1:]}
    text = (args.data_dir / "questions" / f"{args.split}.jsonl").read_text(encoding="utf-8")
    rows = [json.loads(line) for line in text.splitlines()][: args.limit]
    model = partial(complete, args.base_url, args.model)
    with (
        Sandbox() as sandbox,
        Sandbox(timeout=BENCHMARK_TIMEOUT) as gold_sandbox,
        path.open("a", encoding="utf-8", newline="\n") as file,
    ):
        for number, row in enumerate(rows, 1):
            if row["question_id"] in done:
                continue
            database = (
                args.data_dir / DATABASES[args.split] / row["db_id"] / f"{row['db_id']}.sqlite"
            )
            answer = agent.answer(
                database,
                row["question"],
                row["evidence"],
                model,
                sandbox,
                samples=args.samples,
                repairs=args.repairs,
                budget=args.budget,
            )
            gold = gold_sandbox.run(database, row["SQL"])  # Only after the agent has finished.
            file.write(json.dumps(trace(row, answer, gold), ensure_ascii=False) + "\n")
            file.flush()
            if number % 25 == 0:
                print(f"{number}/{len(rows)}", flush=True)
    print("saved", path)


if __name__ == "__main__":
    main()
