"""Build the fine-tuning examples: the serving prompt and the reply to learn.

    uv run python -m training.build_sft_data --data-dir F:/queryproof-data

Prompts are built here, next to the databases, so GPU sessions need only the output file.
"""

import argparse
from pathlib import Path

from queryproof.prompt import build_prompt
from training.prepare_data import database_path, read_jsonl, write_jsonl
from training.targets import make_target


def build_example(row: dict, databases: Path) -> dict:
    return {
        "question_id": row["question_id"],
        "db_id": row["db_id"],
        "messages": build_prompt(
            database_path(databases, row["db_id"]), row["question"], row["evidence"]
        ),
        "reply_plan": make_target(row["SQL"], with_plan=True),
        "reply_sql": make_target(row["SQL"], with_plan=False),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    data_dir = parser.parse_args().data_dir
    rows = read_jsonl(data_dir / "questions" / "train.jsonl")
    examples = [build_example(row, data_dir / "train_databases") for row in rows]
    output = data_dir / "sft"
    output.mkdir(exist_ok=True)
    write_jsonl(output / "train.jsonl", examples)
    print(len(examples), "examples in", output / "train.jsonl")


if __name__ == "__main__":
    main()
