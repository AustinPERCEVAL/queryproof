"""Answer a question: draft several queries, run them, repair failures, vote, or decline.

The agent sees only the question, the hint and the database. It never sees a gold query.
"""

import math
import re
import time
from collections import Counter
from collections.abc import Callable, Hashable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from queryproof.llm import Completion, PromptTooLongError
from queryproof.prompt import build_prompt, extract_sql
from queryproof.sandbox import Result, Sandbox

SAMPLES = 8
REPAIRS = 0  # Off: with 8 samples it added nothing measurable (results/agent-val.json).
BUDGET_SECONDS = 60.0
QUERY_SECONDS = 15.0
MAX_TOKENS = 512
TEMPERATURE = 1.0
# Fitted on validation for sft-plan-q5_k_m, SAMPLES and REPAIRS by evaluation/calibration.py,
# which writes them to results/agent-val-q5_k_m.json. Fit again when any of those change.
SLOPE, INTERCEPT = 4.002, -2.040
THRESHOLD = 8 / 9
# Text that Qwen reads as a control token, such as the end of a message.
CONTROL_TOKEN = re.compile(r"<(?=\|[a-z_]+\|>|/?(?:think|tool_call|tool_response|tts_\w+)>)")

# Takes messages, and `temperature`, `seed`, `n`, `max_tokens` and `timeout` by keyword.
Model = Callable[..., Completion]


@dataclass(frozen=True)
class Attempt:
    reply: str
    sql: str | None
    result: Result


@dataclass
class Answer:
    """`candidates[0]` is the greedy draft. Each candidate lists its attempts, repairs last."""

    candidates: list[list[Attempt]]
    groups: list[list[int]]  # Candidates that agree, largest group first.
    planned: int  # Candidates asked for. There are fewer if time ran out.
    completion_tokens: int = 0
    out_of_time: bool = False
    seconds: dict[str, float] = field(default_factory=dict)

    @property
    def agreement(self) -> float:
        """Share of planned candidates that back the chosen result. Failed ones count against."""
        return len(self.groups[0]) / self.planned if self.groups else 0.0

    @property
    def confidence(self) -> float:
        """Estimated chance that the answer is correct."""
        if not self.groups:
            return 0.0
        return 1 / (1 + math.exp(-(SLOPE * self.agreement + INTERCEPT)))

    @property
    def declined(self) -> bool:
        return self.agreement < THRESHOLD

    @property
    def best(self) -> Attempt | None:
        return next(iter(self.interpretations), None)

    @property
    def interpretations(self) -> list[Attempt]:
        """One attempt per distinct result, most votes first. Show a few when declining."""
        return [self.candidates[group[0]][-1] for group in self.groups]


def answer(
    database: Path,
    question: str,
    evidence: str,
    model: Model,
    sandbox: Sandbox,
    *,
    samples: int = SAMPLES,
    repairs: int = REPAIRS,
    budget: float = BUDGET_SECONDS,
) -> Answer:
    start = time.perf_counter()
    deadline = start + budget
    out = Answer(candidates=[], groups=[], planned=samples + 1)
    messages = build_prompt(database, question, evidence)
    results: dict[str, Result] = {}

    def remaining() -> float:
        return deadline - time.perf_counter()

    def ask(messages: list[dict], **settings) -> list[str]:
        """Return the replies, or none if the time is up."""
        if remaining() <= 0:
            out.out_of_time = True
            return []
        try:
            reply = model(defuse(messages), max_tokens=MAX_TOKENS, timeout=remaining(), **settings)
        except TimeoutError:
            out.out_of_time = True
            return []
        out.completion_tokens += reply.completion_tokens
        return [reply.text, *reply.more]

    def run(reply: str) -> Attempt:
        sql = extract_sql(reply)
        if sql is None:
            return Attempt(reply, None, Result("rejected", message="The reply has no SQL query"))
        if sql not in results:
            if remaining() <= 0:
                out.out_of_time = True
                return Attempt(reply, sql, Result("timeout", message="Out of time"))
            sandbox.timeout = min(QUERY_SECONDS, remaining())
            results[sql] = sandbox.run(database, sql)
        return Attempt(reply, sql, results[sql])

    def lap(name: str) -> None:
        out.seconds[name] = time.perf_counter() - start - sum(out.seconds.values())

    drafts = ask(messages, temperature=0.0, seed=0, n=1)
    lap("greedy")
    if samples:
        drafts += ask(messages, temperature=TEMPERATURE, seed=1, n=samples)
        lap("sample")
    out.candidates = [[run(reply)] for reply in drafts]
    lap("execute")

    for round_ in range(repairs):
        failed = [c for c in out.candidates if c[-1].result.status != "ok"]
        if not failed or remaining() <= 0:
            break

        def repair(numbered: tuple[int, list[Attempt]], round_=round_) -> list[str]:
            index, candidate = numbered
            seed = 100 * (round_ + 1) + index
            prompt = messages + repair_messages(candidate[-1])
            try:
                return ask(prompt, temperature=TEMPERATURE, seed=seed, n=1)
            except PromptTooLongError:
                return []

        with ThreadPoolExecutor(len(failed)) as pool:
            replies = list(pool.map(repair, enumerate(failed)))
        for candidate, reply in zip(failed, replies, strict=True):
            candidate += [run(text) for text in reply]
        lap(f"repair_{round_ + 1}")

    out.groups = vote([result_key(c[-1].result) for c in out.candidates])
    return out


def defuse(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    """Break up control tokens in questions and stored text, so that they cannot forge messages."""
    return [m | {"content": CONTROL_TOKEN.sub("< ", m["content"])} for m in messages]


def repair_messages(attempt: Attempt) -> list[dict[str, str]]:
    problem = f"{attempt.result.status}: {attempt.result.message}"[:500]
    return [
        {"role": "assistant", "content": attempt.reply},
        {
            "role": "user",
            "content": f"That query failed with this message:\n{problem}\n\n"
            "Fix it using only tables and columns from the schema. "
            "Think briefly, then give one SELECT query in a ```sql block.",
        },
    ]


def result_key(result: Result) -> Hashable | None:
    """Equal for results with the same rows in any order. None for a query that failed."""
    if result.status != "ok":
        return None
    rows = (
        tuple(float(f"{v:.9g}") if isinstance(v, float) else v for v in row) for row in result.rows
    )
    return frozenset(Counter(rows).items())


def vote(keys: list[Hashable | None]) -> list[list[int]]:
    """Group candidates by result, largest group first. Ties go to the earliest candidate."""
    groups: dict[Hashable, list[int]] = {}
    for index, key in enumerate(keys):
        if key is not None:
            groups.setdefault(key, []).append(index)
    return sorted(groups.values(), key=len, reverse=True)
