import time

import pytest

from queryproof.compare import is_ordered, official_match, strict_match
from queryproof.sandbox import Result


def ok(*rows):
    return Result("ok", rows=list(rows))


@pytest.mark.parametrize(
    ("predicted", "gold", "official", "strict"),
    [
        (ok((1, "a"), (2, "b")), ok((2, "b"), (1, "a")), True, True),
        (ok((1,), (1,)), ok((1,)), True, False),
        (ok((1,), (1,), (2,)), ok((1,), (2,), (2,)), True, False),
        (ok(("a", 1)), ok((1, "a")), False, False),
        (ok((1,)), ok((1, 2)), False, False),
        (ok((None,)), ok((None,)), True, True),
        (ok((None,)), ok((0,)), False, False),
        (ok(("1",)), ok((1,)), False, False),
        (ok((1,)), ok((1.0,)), True, True),
        (ok((0.1 + 0.2,)), ok((0.3,)), False, True),
        (ok((0.31,)), ok((0.3,)), False, False),
        (ok((10_000_000_001,)), ok((10_000_000_002,)), False, False),
        (ok(), ok(), True, True),
        (ok(), ok((1,)), False, False),
        (Result("error"), ok(), False, False),
        (Result("too_large", rows=[(1,)]), ok((1,)), False, False),
    ],
    ids=[
        "row order", "duplicate", "duplicate counts", "column order", "column count", "null",
        "null is not zero", "text is not number", "int equals float", "float noise",
        "real float difference", "large ids", "both empty", "empty", "failed", "truncated",
    ],
)  # fmt: skip
def test_unordered_comparison(predicted, gold, official, strict):
    assert official_match(predicted, gold) is official
    assert strict_match(predicted, gold, ordered=False) is strict


def test_float_noise_does_not_mispair_rows():
    predicted = ok((0.3, "a"), (0.1 + 0.2, "b"), (0.3, 5), (0.1 + 0.2, 4))
    gold = ok((0.1 + 0.2, "a"), (0.3, "b"), (0.1 + 0.2, 5), (0.3, 4))
    assert strict_match(predicted, gold, ordered=False)


def test_large_noisy_results_compare_quickly():
    gold = [(i / 7,) for i in range(1, 50_001)]
    predicted = [(value * (1 + 1e-12),) for (value,) in reversed(gold)]
    start = time.monotonic()
    assert strict_match(ok(*predicted), ok(*gold), ordered=False)
    assert time.monotonic() - start < 3


def test_order_counts_only_when_requested():
    assert not strict_match(ok((1,), (2,)), ok((2,), (1,)), ordered=True)
    assert strict_match(ok((0.1 + 0.2,), (2,)), ok((0.3,), (2,)), ordered=True)


@pytest.mark.parametrize("compare", [official_match, lambda p, g: strict_match(p, g, False)])
def test_unusable_gold_is_an_error_not_a_wrong_answer(compare):
    with pytest.raises(ValueError, match="Gold result is unusable"):
        compare(ok((1,)), Result("too_large", rows=[(1,)]))


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("SELECT a FROM t ORDER BY a LIMIT 3", True),
        ("SELECT a FROM t UNION SELECT b FROM t ORDER BY 1", True),
        ("SELECT a FROM (SELECT a FROM t ORDER BY a)", False),
        ("SELECT RANK() OVER (ORDER BY a) FROM t", False),
    ],
)
def test_is_ordered(sql, expected):
    assert is_ordered(sql) is expected
