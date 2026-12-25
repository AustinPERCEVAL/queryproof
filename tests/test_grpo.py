import json
import sqlite3
from collections import Counter
from contextlib import closing
from types import SimpleNamespace

import pytest

from training.build_grpo_data import choose


def make_database(folder):
    path = folder / "shop" / "shop.sqlite"
    path.parent.mkdir()
    with closing(sqlite3.connect(path)) as connection:
        connection.executescript("CREATE TABLE item (name TEXT); INSERT INTO item VALUES ('pen');")


def test_questions_that_reward_luck_or_fail_are_left_out(tmp_path):
    make_database(tmp_path)
    queries = {
        "good": "SELECT name FROM item",
        "zero": "SELECT COUNT(*) FROM item WHERE name = 'cup'",
        "broken": "SELECT nope FROM item",
    }
    rows = [{"question_id": k, "db_id": "shop", "SQL": sql} for k, sql in queries.items()]
    kept, dropped = choose(rows, dict.fromkeys(queries, ["prompt"]), tmp_path)
    assert kept == [
        {
            "question_id": "good",
            "db_id": "shop",
            "messages": ["prompt"],
            "gold_sql": queries["good"],
        }
    ]
    assert +dropped == Counter({"result is just 0": 1, "error": 1})


def test_reward_saves_every_sample(tmp_path):
    pytest.importorskip("trl", reason="needs the train dependency group")
    from training.grpo import make_reward

    make_database(tmp_path)
    metrics, samples = {}, tmp_path / "samples.jsonl"
    rewards = make_reward("simple", tmp_path, samples)(
        completions=["```sql\nSELECT name FROM item\n```", "no idea"],
        question_id=["a", "a"],
        db_id=["shop", "shop"],
        gold_sql=["SELECT name FROM item"] * 2,
        trainer_state=SimpleNamespace(global_step=3),
        log_metric=metrics.__setitem__,
        prompts=["p", "p"],
    )
    assert rewards == [1.0, 0.0]
    assert metrics["outcome/correct"] == 0.5
    saved = [json.loads(line) for line in samples.read_text(encoding="utf-8").splitlines()]
    assert [(row["step"], row["outcome"]) for row in saved] == [(3, "correct"), (3, "no_sql")]


def test_pilot_reads_its_training_log():
    pytest.importorskip("trl", reason="needs the train dependency group")
    from kaggle_jobs.grpo_pilot import read_log

    line = "{{'grad_norm': '{}', 'outcome/correct': '0.5', 'step_time': '{}'}}\n"
    log = line.format("nan", "61.42") + line.format("1.2", "36.15") + line.format("1", "4e+01")
    result = read_log(log + "peak GPU memory: 4.03 GiB")
    assert (result["steps"], result["first_step_seconds"]) == (3, 61.42)
    assert (result["median_step_seconds"], result["peak_gib"]) == (40.0, 4.03)
    assert len(result["grad_norm"]) == 3
