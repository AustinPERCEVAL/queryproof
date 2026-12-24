"""Evaluate a served model on the validation, dev or test questions.

    uv run python -m evaluation.run_eval --data-dir F:/queryproof-data --name base \\
        --base-url http://localhost:8080/v1 --model qwen --revision <commit or file hash>

Generations are cached in the data directory, so an interrupted run continues where it stopped.
Writes settings, metrics and predictions to `results/<name>.json`.
"""

import argparse
import hashlib
import json
import sqlite3
import statistics
import subprocess
from collections import Counter, defaultdict
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from evaluation.stats import accuracy_interval
from queryproof.compare import is_ordered, official_match, strict_match
from queryproof.llm import Completion, PromptTooLongError, complete
from queryproof.prompt import MAX_SCHEMA_CHARS, build_prompt, extract_sql
from queryproof.sandbox import BENCHMARK_TIMEOUT, Result, run_many

ROOT = Path(__file__).parent.parent
DATABASES = {
    "validation": "train_databases",
    "dev": "dev_databases",  # Standard BIRD dev: a second test set, not for tuning.
    "test": "test_databases",
}


def generate(
    prompts: dict, server: dict, cache_path: Path, workers: int, fresh: bool
) -> dict[object, Completion | None]:
    """Complete each prompt, reusing cached replies. None means the prompt was too long."""
    replies, missing = {}, {}
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with (
        closing(sqlite3.connect(cache_path, autocommit=True)) as cache,
        ThreadPoolExecutor(workers) as pool,
    ):
        cache.execute("CREATE TABLE IF NOT EXISTS reply (key TEXT PRIMARY KEY, value TEXT)")
        for question_id, messages in prompts.items():
            identity = {k: v for k, v in server.items() if k != "base_url"} | {"messages": messages}
            key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
            row = cache.execute("SELECT value FROM reply WHERE key = ?", (key,)).fetchone()
            if row and not fresh:
                value = json.loads(row[0])
                replies[question_id] = Completion(**value) if value else None
            else:
                missing[question_id] = (key, messages)

        settings = {k: v for k, v in server.items() if k != "revision"}
        futures = {
            pool.submit(complete, messages=messages, **settings): (question_id, key)
            for question_id, (key, messages) in missing.items()
        }
        try:
            for done, future in enumerate(as_completed(futures), 1):
                question_id, key = futures[future]
                try:
                    reply = future.result()
                except PromptTooLongError:
                    reply = None
                replies[question_id] = reply
                value = json.dumps(asdict(reply) if reply else None)
                cache.execute("INSERT OR REPLACE INTO reply VALUES (?, ?)", (key, value))
                if done % 50 == 0:
                    print(f"{done}/{len(futures)} generated", flush=True)
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    return replies


def score(rows: list[dict], replies: dict, databases: Path, workers: int) -> Iterator[dict]:
    """Execute each reply's SQL next to the gold query and compare the results."""
    predicted = [reply and extract_sql(reply.text) for reply in map(replies.get, ids(rows))]
    queries = []
    for row, sql in zip(rows, predicted, strict=True):
        database = databases / row["db_id"] / f"{row['db_id']}.sqlite"
        queries += [(database, row["SQL"]), (database, sql or "")]
    results = run_many(queries, workers, timeout=BENCHMARK_TIMEOUT)
    for row, sql in zip(rows, predicted, strict=True):
        gold, result, reply = next(results), next(results), replies[row["question_id"]]
        if gold.status != "ok":
            raise RuntimeError(f"Gold query {row['question_id']}: {gold.status} {gold.message}")
        yield {
            "question_id": row["question_id"],
            "db_id": row["db_id"],
            "difficulty": row.get("difficulty"),
            "sql": sql,
            "status": status(reply, sql, result),
            "message": result.message if sql else "",
            "official": official_match(result, gold),
            "strict": strict_match(result, gold, ordered=is_ordered(row["SQL"])),
            "finish_reason": reply and reply.finish_reason,
            "seconds": reply and round(reply.seconds, 3),
            "prompt_tokens": reply and reply.prompt_tokens,
            "completion_tokens": reply and reply.completion_tokens,
        }


def ids(rows: list[dict]) -> list:
    return [row["question_id"] for row in rows]


def status(reply: Completion | None, sql: str | None, result: Result) -> str:
    if reply is None:
        return "prompt_too_long"
    return result.status if sql else "no_sql"


def summarize(predictions: list[dict]) -> dict:
    metrics = {"questions": len(predictions)}
    for metric in ("official", "strict"):
        correct = [p[metric] for p in predictions]
        metrics[metric] = {
            "accuracy": sum(correct) / len(correct),
            "interval": accuracy_interval(correct),
        }
    metrics["valid_sql"] = sum(p["status"] == "ok" for p in predictions) / len(predictions)
    metrics["statuses"] = dict(Counter(p["status"] for p in predictions))
    answered = [p for p in predictions if p["seconds"] is not None]
    metrics["cut_off"] = sum(p["finish_reason"] == "length" for p in answered)
    if len(answered) > 1:
        seconds = statistics.quantiles([p["seconds"] for p in answered], n=20, method="inclusive")
        metrics["seconds"] = {"p50": seconds[9], "p95": seconds[18]}
        for tokens in ("prompt_tokens", "completion_tokens"):
            metrics[f"mean_{tokens}"] = statistics.fmean(p[tokens] for p in answered)
    for group in ("difficulty", "db_id"):
        members = defaultdict(list)
        for p in predictions:
            if p[group]:
                members[p[group]].append(p)
        metrics[f"by_{group}"] = {
            name: {
                "questions": len(group_predictions),
                "official": sum(p["official"] for p in group_predictions) / len(group_predictions),
                "strict": sum(p["strict"] for p in group_predictions) / len(group_predictions),
            }
            for name, group_predictions in sorted(members.items())
        }
    return metrics


def evaluate(
    data_dir: Path,
    split: str,
    server: dict,
    *,
    evidence: bool = True,
    max_schema_chars: int = MAX_SCHEMA_CHARS,
    link_values: bool = True,
    limit: int | None = None,
    workers: int = 4,
    fresh: bool = False,
) -> tuple[dict, list[dict]]:
    text = (data_dir / "questions" / f"{split}.jsonl").read_text(encoding="utf-8")
    rows = [json.loads(line) for line in text.splitlines()][:limit]
    databases = data_dir / DATABASES[split]
    prompts = {
        row["question_id"]: build_prompt(
            databases / row["db_id"] / f"{row['db_id']}.sqlite",
            row["question"],
            row["evidence"] if evidence else "",
            max_schema_chars=max_schema_chars,
            link_values=link_values,
        )
        for row in rows
    }
    replies = generate(prompts, server, data_dir / "cache" / "replies.sqlite", workers, fresh)
    predictions = list(score(rows, replies, databases, workers))
    return summarize(predictions), predictions


def git(*command: str) -> str:
    return subprocess.run(  # noqa: S603
        ["git", *command],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--split", choices=DATABASES, default="validation")
    parser.add_argument("--name", required=True, help="name of the file in results/")
    parser.add_argument("--base-url", required=True, help="server address ending in /v1")
    parser.add_argument("--model", required=True, help="model name on the server")
    parser.add_argument("--revision", required=True, help="exact weights: commit or file hash")
    parser.add_argument("--no-evidence", action="store_true", help="leave out BIRD's hints")
    parser.add_argument("--max-schema-chars", type=int, default=MAX_SCHEMA_CHARS)
    parser.add_argument("--no-values", action="store_true", help="skip value matching")
    parser.add_argument("--max-tokens", type=int, default=1024)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--limit", type=int, help="first N questions, validation only")
    parser.add_argument("--fresh", action="store_true", help="ignore cached replies")
    args = parser.parse_args()
    if args.split != "validation" and args.limit:
        parser.error(
            "Use validation for partial runs. The dev and test sets are for full, final runs."
        )
    output = ROOT / "results" / f"{args.name}.json"
    if output.exists():
        parser.error(f"{output} exists. Choose another --name.")

    server = {
        "base_url": args.base_url,
        "model": args.model,
        "revision": args.revision,
        "max_tokens": args.max_tokens,
        "temperature": args.temperature,
        "seed": args.seed,
    }
    settings = server | {
        "split": args.split,
        "evidence": not args.no_evidence,
        "max_schema_chars": args.max_schema_chars,
        "link_values": not args.no_values,
        "limit": args.limit,
        "workers": args.workers,
        "query_timeout": BENCHMARK_TIMEOUT,
        "started": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": git("rev-parse", "HEAD"),
        "uncommitted_changes": bool(git("status", "--porcelain")),
    }
    metrics, predictions = evaluate(
        args.data_dir,
        args.split,
        server,
        evidence=settings["evidence"],
        max_schema_chars=args.max_schema_chars,
        link_values=settings["link_values"],
        limit=args.limit,
        workers=args.workers,
        fresh=args.fresh,
    )
    run = {"settings": settings, "metrics": metrics, "predictions": predictions}
    text = json.dumps(run, indent=1, ensure_ascii=False)
    output.write_text(text + "\n", encoding="utf-8", newline="\n")
    if args.split != "validation":
        with (ROOT / "results" / "test_runs.md").open("a", encoding="utf-8", newline="\n") as log:
            log.write(
                f"- {settings['started']} `{args.name}` ({args.split}): "
                f"{args.model} at {args.revision}, "
                f"official {metrics['official']['accuracy']:.1%}, commit {settings['commit'][:7]}\n"
            )
    for metric in ("official", "strict"):
        low, high = metrics[metric]["interval"]
        print(f"{metric}: {metrics[metric]['accuracy']:.1%} (95% CI {low:.1%} to {high:.1%})")
    print("statuses:", metrics["statuses"], "cut off:", metrics["cut_off"])
    print("saved", output)


if __name__ == "__main__":
    main()
