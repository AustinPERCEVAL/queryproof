import sqlite3
from contextlib import closing

import pytest

from training.rewards import score_replies

GOLD = "SELECT name FROM singer WHERE age > 30"


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    path = tmp_path_factory.mktemp("rewards") / "music.sqlite"
    with closing(sqlite3.connect(path)) as connection:
        connection.executescript(
            """
            CREATE TABLE singer (id INTEGER, name TEXT, age INTEGER, city TEXT);
            INSERT INTO singer VALUES (1, 'Ann', 40, 'Oslo'), (2, 'Bo', 20, 'Rome'),
                (3, 'Cy', 50, 'Oslo');
            CREATE TABLE song (title TEXT, singer_id INTEGER);
            INSERT INTO song VALUES ('Hey', 1);
            """
        )
    return path


def block(sql: str) -> str:
    return f"Tables: x\n\n```sql\n{sql}\n```"


# reply, simple reward, dense reward, outcome
CASES = {
    "correct": (block(GOLD), 1.0, 1.0, "correct"),
    "correct another way": (
        block("SELECT s.name FROM singer AS s WHERE s.age >= 40"),
        1.0,
        1.0,
        "correct",
    ),
    # Same tables, both gold columns: full partial credit.
    "wrong filter": (block("SELECT name FROM singer WHERE age < 30"), 0.1, 0.3, "wrong"),
    # Same table, one of three columns shared: 0.1 + 0.2 * (1 + 1/3) / 2.
    "wrong column": (block("SELECT city FROM singer WHERE age > 30"), 0.1, 0.2333, "wrong"),
    "unrelated table": (block("SELECT title FROM song"), 0.1, 0.1, "wrong"),
    # Four columns to hit two, so stuffing earns less than an honest near miss.
    "every column": (block("SELECT id, name, age, city FROM singer"), 0.1, 0.25, "wrong"),
    "duplicates": (block(f"{GOLD} UNION ALL {GOLD}"), 0.1, 0.3, "wrong"),
    "missing column": (block("SELECT nam FROM singer"), 0.0, 0.0, "error"),
    "not a query": (block("DROP TABLE singer"), 0.0, 0.0, "rejected"),
    "two statements": (block(f"{GOLD}; {GOLD}"), 0.0, 0.0, "rejected"),
    "two blocks": (block(GOLD) + "\n" + block(GOLD), 0.0, 0.0, "several_blocks"),
    "constant": (block("SELECT 'Ann' UNION SELECT 'Cy'"), 0.0, 0.0, "no_table"),
    "constant behind a CTE": (
        block("WITH t AS (SELECT 'Ann' UNION SELECT 'Cy') SELECT * FROM t"),
        0.0,
        0.0,
        "no_table",
    ),
    "no rows": (block("SELECT name FROM singer WHERE age > 99"), 0.0, 0.0, "empty"),
    "only NULL": (block("SELECT MAX(age) FROM singer WHERE age > 99"), 0.0, 0.0, "empty"),
    "no SQL": ("I do not know.", 0.0, 0.0, "no_sql"),
    "nothing": ("", 0.0, 0.0, "no_sql"),
}


def test_rewards_on_hand_written_replies(database):
    replies = [case[0] for case in CASES.values()]
    scores = score_replies(replies, [database] * len(replies), [GOLD] * len(replies))
    for (name, (_, simple, dense, outcome)), score in zip(CASES.items(), scores, strict=True):
        assert score.outcome == outcome, name
        assert score.simple == simple, name
        assert score.dense == pytest.approx(dense, abs=1e-3), name


def test_wrong_answers_score_well_below_correct_ones(database):
    wrong = [case for case in CASES.values() if case[3] != "correct"]
    assert max(case[2] for case in wrong) <= 0.3


def test_order_counts_only_when_the_gold_query_orders(database):
    reply = block("SELECT name FROM singer ORDER BY age DESC")
    golds = ["SELECT name FROM singer", "SELECT name FROM singer ORDER BY age"]
    scores = score_replies([reply] * 2, [database] * 2, golds)
    assert [score.outcome for score in scores] == ["correct", "wrong"]


def test_a_failing_gold_query_gives_no_reward_and_does_not_raise(database):
    (score,) = score_replies([block(GOLD)], [database], ["SELECT nope FROM singer"])
    assert (score.simple, score.dense, score.outcome) == (0.0, 0.0, "gold_failed")
