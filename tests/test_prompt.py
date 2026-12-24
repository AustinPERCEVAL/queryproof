import pytest

from queryproof.prompt import build_messages, extract_sql


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ("Plan.\n```sql\nSELECT 1\n```\nDone.", "SELECT 1"),
        ("```SQL\r\nSELECT 1;\r\n```", "SELECT 1;"),
        ("```sqlite\nSELECT 1\n```", "SELECT 1"),
        ("```\nSELECT 1\n```", "SELECT 1"),
        ("```sql\nSELECT 1\n```\nBetter:\n```sql\nSELECT 2\n```", "SELECT 2"),
        ("```sql\nSELECT 1\n```\n```python\nprint(2)\n```", "SELECT 1"),
        ("<think>\n```sql\nSELECT 0\n```\n</think>\n```sql\nSELECT 1\n```", "SELECT 1"),
        ("```sql\nSELECT 1", "SELECT 1"),
        ("The query is:\nSELECT a\nFROM t", "SELECT a\nFROM t"),
        ("with x as (select 1) select * from x", "with x as (select 1) select * from x"),
        ("With this schema I cannot answer.", None),
        ("```python\nprint(1)\n```", None),
        ("```sql\n```", None),
        ("", None),
    ],
)
def test_extract_sql(reply, expected):
    assert extract_sql(reply) == expected


def test_hint_appears_only_when_given():
    with_hint = build_messages("CREATE TABLE t (a);", "How many?", " a means b ")[-1]["content"]
    assert "Question: How many?\nHint: a means b\n" in with_hint
    assert "Hint" not in build_messages("CREATE TABLE t (a);", "How many?")[-1]["content"]
