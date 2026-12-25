"""Choose the training questions for GRPO: the serving prompt, the database and the gold query.

    uv run python -m training.build_grpo_data --data-dir F:/queryproof-data

Run after `training.build_sft_data`. Leaves out questions that would make rewards slow or
unreliable, and databases that are not in the Kaggle bundle.
"""

import argparse
from collections import Counter
from pathlib import Path

from queryproof.sandbox import Result, run_many
from training.prepare_data import (
    MAX_BUNDLED_DATABASE_BYTES,
    database_path,
    read_jsonl,
    write_jsonl,
)

MAX_GOLD_SECONDS = 2.0


def problem(gold: Result) -> str | None:
    if gold.status != "ok":
        return gold.status
    # A wrong count is often 0 too, so these questions would reward luck.
    return "result is just 0" if gold.rows == [(0,)] else None


def choose(rows: list[dict], messages: dict, databases: Path) -> tuple[list[dict], Counter]:
    paths = [database_path(databases, row["db_id"]) for row in rows]
    small = [path.stat().st_size <= MAX_BUNDLED_DATABASE_BYTES for path in paths]
    dropped = Counter({"database too large": small.count(False)})
    candidates = [(r, p) for r, p, keep in zip(rows, paths, small, strict=True) if keep]
    golds = run_many([(path, row["SQL"]) for row, path in candidates], timeout=MAX_GOLD_SECONDS)
    kept = []
    for (row, _), gold in zip(candidates, golds, strict=True):
        if reason := problem(gold):
            dropped[reason] += 1
        else:
            kept.append(
                {
                    "question_id": row["question_id"],
                    "db_id": row["db_id"],
                    "messages": messages[row["question_id"]],
                    "gold_sql": row["SQL"],
                }
            )
    return kept, dropped


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    data_dir = parser.parse_args().data_dir
    rows = read_jsonl(data_dir / "questions" / "train.jsonl")
    messages = {
        example["question_id"]: example["messages"]
        for example in read_jsonl(data_dir / "sft" / "train.jsonl")
    }
    kept, dropped = choose(rows, messages, data_dir / "train_databases")
    output = data_dir / "grpo"
    output.mkdir(exist_ok=True)
    write_jsonl(output / "grpo.jsonl", kept)
    print(len(kept), "questions in", output / "grpo.jsonl", "- left out:", dict(dropped))


if __name__ == "__main__":
    main()
