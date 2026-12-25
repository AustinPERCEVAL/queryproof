"""Score sampled replies for GRPO by running their SQL next to the gold query.

Reward A ("simple"): 1.0 for the strict gold result, 0.1 for any other result with rows, else 0.
Reward B ("dense"): the same, plus up to 0.2 on a wrong result for using the gold names.

Replies that could collect reward without answering get 0: more than one SQL block, no table when
the gold query reads one, or a result that is empty or only NULLs. SQL that fails to run gets 0 too,
so an error never pays more than an answer.
"""

from dataclasses import dataclass
from pathlib import Path

import sqlglot
from sqlglot import exp

from queryproof.compare import is_ordered, strict_match
from queryproof.prompt import FENCE, extract_sql
from queryproof.sandbox import Result, run_many

RAN = 0.1
MAX_PARTIAL = 0.2
# Every gold query kept for GRPO finishes well within this (see build_grpo_data.py).
TIMEOUT = 15.0


@dataclass(frozen=True)
class Score:
    simple: float
    dense: float
    outcome: str


def names(sql: str) -> tuple[set[str], set[str]]:
    """Lowercase tables and columns a query mentions, without the names it defines itself."""
    tree = sqlglot.parse_one(sql, dialect="sqlite")
    common = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    tables = {table.name.lower() for table in tree.find_all(exp.Table)} - common
    return tables, {column.name.lower() for column in tree.find_all(exp.Column)}


def overlap(left: set[str], right: set[str]) -> float:
    """Shared share of both sets, so listing every column does not pay."""
    return len(left & right) / len(left | right) if left | right else 1.0


def judge(reply: str, sql: str | None, result: Result, gold_sql: str, gold: Result) -> Score:
    blocks = [body for _, body in FENCE.findall(reply.rpartition("</think>")[2]) if body.strip()]
    if len(blocks) > 1:
        return Score(0.0, 0.0, "several_blocks")
    if sql is None:
        return Score(0.0, 0.0, "no_sql")
    if result.status != "ok":
        return Score(0.0, 0.0, result.status)
    (tables, columns), (gold_tables, gold_columns) = names(sql), names(gold_sql)
    if gold_tables and not tables:
        return Score(0.0, 0.0, "no_table")
    if is_empty(result):
        return Score(0.0, 0.0, "empty")
    if strict_match(result, gold, ordered=is_ordered(gold_sql)):
        return Score(1.0, 1.0, "correct")
    shared = (overlap(tables, gold_tables) + overlap(columns, gold_columns)) / 2
    return Score(RAN, RAN + MAX_PARTIAL * shared, "wrong")


def is_empty(result: Result) -> bool:
    return all(value is None for row in result.rows for value in row)


def score_replies(
    replies: list[str], databases: list[Path], gold_sqls: list[str], workers: int = 4
) -> list[Score]:
    """Score each reply. Each gold query runs once, however many replies it has."""
    predicted = [extract_sql(reply) for reply in replies]
    golds = list(dict.fromkeys(zip(databases, gold_sqls, strict=True)))
    queries = golds + [(db, sql or "") for db, sql in zip(databases, predicted, strict=True)]
    # shortcut: starts new sandbox workers on every call, keep them alive if this slows training.
    results = list(run_many(queries, workers, timeout=TIMEOUT))
    gold_results = dict(zip(golds, results, strict=False))
    scores = []
    for reply, sql, result, database, gold_sql in zip(
        replies, predicted, results[len(golds) :], databases, gold_sqls, strict=True
    ):
        gold = gold_results[database, gold_sql]
        if gold.status != "ok":
            # A gold query that times out on a busy machine must not stop hours of training.
            scores.append(Score(0.0, 0.0, "gold_failed"))
        else:
            scores.append(judge(reply, sql, result, gold_sql, gold))
    return scores
