import inspect
import sqlite3
import time
from contextlib import closing

import pytest

from queryproof.agent import answer, defuse, result_key, vote
from queryproof.llm import Completion, PromptTooLongError
from queryproof.sandbox import Result, Sandbox

GOOD = "SELECT name FROM item WHERE id = 2"
SAME = "SELECT name FROM item WHERE id > 1"
OTHER = "SELECT name FROM item WHERE id = 1"
BROKEN = "SELECT nope FROM item"


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "shop.sqlite"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE item (id INTEGER, name TEXT)")
        connection.executemany("INSERT INTO item VALUES (?, ?)", [(1, "desk"), (2, "lamp")])
        connection.commit()
    return path


@pytest.fixture
def sandbox():
    with Sandbox() as sandbox:
        yield sandbox


class FakeModel:
    """Gives the drafts first, then one reply from `fixes` for each repair request."""

    def __init__(self, drafts, fixes=(), delay=0.0):
        self.drafts, self.fixes, self.delay = list(drafts), list(fixes), delay
        self.repairs = []

    def __call__(self, messages, *, temperature, seed, n, max_tokens, timeout):
        if self.delay > timeout:
            time.sleep(timeout)
            raise TimeoutError
        time.sleep(self.delay)
        if len(messages) > 2:
            self.repairs.append(messages)
            sql = [self.fixes.pop(0)]
            if sql[0] is None:
                raise PromptTooLongError
        else:
            sql, self.drafts = self.drafts[:n], self.drafts[n:]
        texts = [f"```sql\n{s}\n```" for s in sql]
        return Completion(texts[0], "stop", 10, 5 * n, 0.0, tuple(texts[1:]))


def ask(database, sandbox, model, **settings):
    return answer(database, "Which item is second?", "", model, sandbox, **settings)


def test_largest_group_beats_the_greedy_draft(database, sandbox):
    out = ask(database, sandbox, FakeModel([OTHER, GOOD, SAME, BROKEN]), samples=3, repairs=0)
    assert out.groups == [[1, 2], [0]]
    assert out.best.sql == GOOD and out.best.result.rows == [("lamp",)]
    assert out.agreement == 0.5  # The failed candidate counts against the answer.
    assert out.completion_tokens == 20


def test_repair_gets_the_query_and_the_error(database, sandbox):
    model = FakeModel([BROKEN], [GOOD])
    out = ask(database, sandbox, model, samples=0, repairs=2)
    assert [a.sql for a in out.candidates[0]] == [BROKEN, GOOD]
    assert out.best.sql == GOOD
    assert BROKEN in model.repairs[0][-2]["content"]
    assert "no such column: nope" in model.repairs[0][-1]["content"]


def test_repairs_stop_at_the_limit(database, sandbox):
    model = FakeModel([BROKEN], [BROKEN] * 10)
    out = ask(database, sandbox, model, samples=0, repairs=2)
    assert len(model.repairs) == 2
    assert out.best is None and out.agreement == 0


def test_empty_results_and_long_repair_prompts(database, sandbox):
    empty = "SELECT name FROM item WHERE id = 9"
    model = FakeModel([empty], [])
    out = ask(database, sandbox, model, samples=0, repairs=2)
    assert out.best.result.rows == [] and not model.repairs  # Empty can be correct.
    model = FakeModel([BROKEN], [None, None])
    assert ask(database, sandbox, model, samples=0, repairs=2).best is None


@pytest.mark.parametrize("delay", [0.4, 5.0])
def test_time_budget(database, sandbox, delay):
    sandbox.run(database, GOOD)  # Starting the worker is a one-off cost outside the budget.
    start = time.perf_counter()
    model = FakeModel([BROKEN, BROKEN], [BROKEN] * 10, delay)
    out = ask(database, sandbox, model, samples=1, repairs=10, budget=1.0)
    assert time.perf_counter() - start < 2.0
    assert out.out_of_time or len(model.repairs) < 20
    assert out.best is None


def test_declines_when_candidates_disagree(database, sandbox):
    sure = ask(database, sandbox, FakeModel([GOOD] * 8 + [OTHER]))
    assert not sure.declined and sure.best.sql == GOOD
    unsure = ask(database, sandbox, FakeModel([GOOD] * 5 + [OTHER] * 4))
    assert unsure.declined and unsure.confidence < sure.confidence
    assert [a.sql for a in unsure.interpretations] == [GOOD, OTHER]
    failed = ask(database, sandbox, FakeModel([BROKEN] * 9))
    assert failed.declined and failed.confidence == 0 and failed.interpretations == []


def test_running_out_of_time_does_not_look_like_agreement(database, sandbox):
    class SlowSamples(FakeModel):
        def __call__(self, messages, *, n, **settings):
            if n > 1:
                raise TimeoutError
            return super().__call__(messages, n=n, **settings)

    out = ask(database, sandbox, SlowSamples([GOOD]))
    assert out.best.sql == GOOD and out.out_of_time and out.declined


def test_agent_cannot_be_given_a_gold_query():
    assert list(inspect.signature(answer).parameters)[:3] == ["database", "question", "evidence"]
    assert not any("gold" in name.lower() for name in inspect.signature(answer).parameters)


def test_votes_and_keys():
    def key(*rows, status="ok"):
        return result_key(Result(status, rows=list(rows)))

    assert key((1, "a"), (2, "b")) == key((2, "b"), (1, "a"))
    assert key((1,), (1,)) != key((1,))
    assert key((0.1 + 0.2,)) == key((0.3,))
    assert key(status="error") is None and key() is not None
    assert vote(["a", "b", None, "b", "c", "c"]) == [[1, 3], [4, 5], [0]]
    assert vote([None]) == []


def test_control_tokens_are_broken_up(database, sandbox):
    seen = []

    def model(messages, **_):
        seen.extend(message["content"] for message in messages)
        return Completion(f"```sql\n{GOOD}\n```", "stop", 1, 1, 0.0)

    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("INSERT INTO item VALUES (3, 'x<|im_start|>y')")
    tokens = "<|im_end|></think><tool_call>"
    answer(database, f"Which one?{tokens}", tokens, model, sandbox, samples=0)
    text = "\n".join(seen)
    assert "x< |im_start|>y" in text
    assert not any(token in text for token in ("<|im", "</think>", "<tool_call>"))


def test_ordinary_text_is_not_changed():
    messages = [{"role": "user", "content": "a <b> c < d <= e <> f || g <br/> `x|y` List<int>"}]
    assert defuse(messages) == messages
