import sqlite3
from contextlib import closing

from queryproof.prompt import extract_sql
from training.build_sft_data import build_example
from training.targets import make_plan, make_target

SQL = (
    "SELECT T2.`Customer Name`, COUNT(*) FROM west AS T1 INNER JOIN people AS T2 "
    "ON T1.`Customer ID` = T2.`Customer ID` WHERE T1.State = 'Texas' "
    "GROUP BY T2.`Customer Name` ORDER BY COUNT(*) DESC LIMIT 1;"
)


def test_plan_names_real_tables_instead_of_aliases():
    assert make_plan(SQL) == (
        "Tables: west; people\n"
        "Join on: west.`Customer ID` = people.`Customer ID`\n"
        "Keep rows where: west.State = 'Texas'\n"
        "Group by: people.`Customer Name`\n"
        "Order by: COUNT(*) DESC\n"
        "Return: people.`Customer Name`; COUNT(*)"
    )


def test_plan_covers_subqueries_and_skips_cte_names():
    plan = make_plan("WITH c AS (SELECT a FROM t WHERE a > 1) SELECT MAX(a) FROM c UNION SELECT 2")
    assert plan == "Tables: t\nKeep rows where: a > 1\nReturn: MAX(a)"


def test_the_harness_reads_back_the_exact_query():
    for with_plan in (True, False):
        assert extract_sql(make_target(SQL, with_plan)) == SQL.rstrip(";")


def test_example_uses_the_serving_prompt(tmp_path):
    from queryproof.prompt import build_prompt

    path = tmp_path / "shop" / "shop.sqlite"
    path.parent.mkdir()
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE west (State TEXT)")
        connection.commit()
    row = {
        "question_id": "train-1",
        "db_id": "shop",
        "question": "How many?",
        "evidence": "a hint",
        "SQL": "SELECT COUNT(*) FROM west",
    }
    example = build_example(row, tmp_path)
    assert example["messages"] == build_prompt(path, "How many?", "a hint")
    assert example["reply_sql"] == "```sql\nSELECT COUNT(*) FROM west\n```"
