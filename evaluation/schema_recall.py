"""Measure how often schema selection keeps every column the gold query reads.

    uv run python -m evaluation.schema_recall --data-dir F:/queryproof-data

Uses the validation questions and writes `results/schema_recall.json`.
"""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from queryproof.linking import find_values, select_schema
from queryproof.schema import load_schema

LIMITS = (4_000, 6_000, 8_000, 10_000, 12_000)
OUTPUT = Path(__file__).parent.parent / "results" / "schema_recall.json"


def columns_read(database: Path, sql: str) -> set[tuple[str, str]]:
    """Ask SQLite itself which (table, column) pairs a query reads, in lowercase."""
    read = set()

    def record(action, table, column, *_):
        if action == sqlite3.SQLITE_READ and column and not table.startswith("sqlite_"):
            read.add((table.lower(), column.lower()))
        return sqlite3.SQLITE_OK

    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        connection.set_authorizer(record)
        connection.execute(f"EXPLAIN {sql}")
    return read


def kept_everything(database: Path, text: str, gold: set[tuple[str, str]], limit: int) -> bool:
    tables = select_schema(load_schema(database), text, find_values(database, text), limit)
    return gold <= {(t.name.lower(), c.name.lower()) for t in tables for c in t.columns}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    data_dir = parser.parse_args().data_dir
    lines = (data_dir / "questions" / "validation.jsonl").read_text(encoding="utf-8").splitlines()
    rows = []
    for row in map(json.loads, lines):
        database = data_dir / "train_databases" / row["db_id"] / f"{row['db_id']}.sqlite"
        rows.append((row, database, columns_read(database, row["SQL"])))
    results = {}
    for name, with_hints in (("with_hints", True), ("without_hints", False)):
        results[name] = {
            limit: sum(
                kept_everything(
                    database,
                    f"{row['question']}\n{row['evidence'] if with_hints else ''}",
                    gold,
                    limit,
                )
                for row, database, gold in rows
            )
            / len(rows)
            for limit in LIMITS
        }
        print(name, {limit: f"{share:.1%}" for limit, share in results[name].items()})
    OUTPUT.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
