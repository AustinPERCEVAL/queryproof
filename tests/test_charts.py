import pytest

from queryproof.charts import choose_chart


@pytest.mark.parametrize(
    ("columns", "rows", "expected"),
    [
        (["name", "n"], [("a", 1), ("b", 2.5)], ("bar", 0, 1)),
        (["n", "name"], [(1, "a"), (2, "b")], ("bar", 1, 0)),
        (["year", "n"], [(1996, 5), (1997, 3), (1998, 9)], ("line", 0, 1)),
        (["month", "n"], [("1997-01", 5), ("1997-02", 3), ("1997-03", 9)], ("line", 0, 1)),
        (["year", "n"], [(1998, 5), (1996, 3), (1997, 9)], ("bar", 0, 1)),  # Not in order.
        (["name", "paid"], [("a", 1), ("b", 2)], ("bar", 0, 1)),
    ],
)
def test_charts(columns, rows, expected):
    chart = choose_chart(columns, rows)
    assert (chart["type"], chart["label"], chart["value"]) == expected


@pytest.mark.parametrize(
    ("columns", "rows"),
    [
        (["n"], [(1,), (2,)]),
        (["name", "n"], [("a", 1)]),
        (["name", "n"], [("a", 1), ("a", 2)]),
        (["name", "n"], [("a", 1), ("b", None)]),
        (["name", "n"], [("a", 1), (None, 2)]),
        (["name", "n"], [("a", 1), ("b", float("inf"))]),
        (["name", "CustomerID"], [("a", 1), ("b", 2)]),
        (["title", "release_year"], [("a", 1997), ("b", 1998)]),
        (["height", "weight"], [(1.5, 60), (1.7, 70)]),
        (["name", "n"], [(f"item {i}", i) for i in range(26)]),
        (["a", "b", "c"], [("a", 1, 2), ("b", 2, 3)]),
    ],
)
def test_only_a_table(columns, rows):
    assert choose_chart(columns, rows) is None
